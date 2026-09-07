"""OCR readers running on the console's own machine.

An adapter because everything here is measurement and process control: reading `/proc`,
counting cores, spawning `ocr_client` and killing it again. What the numbers *mean* is
`domain/policy/ocr_fleet.py`, which this hands them to.

**Why local readers exist at all.** The OCR design is a pull API -- desktops elsewhere claim
work over HTTP -- and that stays the main path. But a browser cannot start a process on the
machine somebody is viewing the console from, and the console's own host is usually the one
machine with spare cores, tesseract already installed and no network hop to the blob store.

**Several readers share one token, by design.** `queue.claim` is `FOR UPDATE SKIP LOCKED` in a
single statement, so two processes asking at the same moment cannot be handed the same image.
`ocr-desktop@.service` already assumes this -- it is a systemd template with one `OCR_TOKEN`
across every instance.
"""

import os
import signal
import subprocess
import time
from pathlib import Path

from crawler.domain.policy import ocr_fleet as policy

WORKSPACE_DIR = Path(__file__).resolve().parents[2]
RUN_DIR = WORKSPACE_DIR / "run"

#: The worker name local readers register under. One name, however many processes: the roster
#: counts machines that read images, and this is one machine.
LOCAL_WORKER_NAME = "this-server"


def _pid_file(index):
    return RUN_DIR / f"ocr_local_{index}.pid"


def log_file(index):
    return RUN_DIR / f"ocr_local_{index}.log"


def capacity(api_url=None):
    """What this machine can spare, measured now.

    `os.cpu_count()` and `getloadavg()` rather than anything from a package: this runs on the
    crawler box, and a sizing check is not worth a dependency.
    """
    cores = os.cpu_count() or 1
    try:
        load = os.getloadavg()[0]
    except (OSError, AttributeError):       # not Linux, or /proc unavailable
        load = 0.0
    available_mb = _available_ram_mb()
    instances, reason = policy.recommend(cores=cores, load_average=load,
                                         available_ram_mb=available_mb)
    return {
        "cores": cores,
        "load_average": round(load, 2),
        "available_ram_mb": available_mb,
        "recommended": instances,
        "reason": reason,
        "tesseract": tesseract_version(),
        "api_reachable": api_reachable(api_url) if api_url else None,
    }


def _available_ram_mb():
    """MemAvailable, which is what can actually be handed out -- not MemFree.

    MemFree excludes reclaimable page cache and reads as almost nothing on a box that has been
    up for days, which would refuse every request on a machine with plenty to spare.
    """
    try:
        for line in (Path("/proc/meminfo").read_text()).splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return 0


def api_reachable(url, timeout=2.0):
    """Whether the OCR pull API answers here.

    Checked for the same reason as tesseract: without it every reader starts, fails to claim
    and retries forever, which from the console looks exactly like a queue that will not drain.
    `urllib` rather than `requests` — this is one loopback GET and the adapter should not pull
    a dependency in for it.
    """
    import urllib.error
    import urllib.request
    try:
        with urllib.request.urlopen(f"{url.rstrip('/')}/status", timeout=timeout) as answer:
            return 200 <= answer.status < 500      # 401 still proves something is listening
    except urllib.error.HTTPError:
        return True                                 # answered, and refused us — that is fine
    except Exception:  # noqa: BLE001 - unreachable is the answer, not an error to raise
        return False


def tesseract_version():
    """The OCR engine's version, or None when it is not installed.

    Checked and reported rather than assumed: without tesseract every reader starts, fails on
    its first image and exits, which from the console looks like the queue not draining.
    """
    try:
        out = subprocess.run(["tesseract", "--version"], capture_output=True, text=True,
                             timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    first = (out.stdout or out.stderr or "").splitlines()
    return first[0].strip() if first else None


def _alive(pid):
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return False
    return True


def running():
    """The live local readers, as [{index, pid}], cleaning up any stale pid file it finds."""
    if not RUN_DIR.exists():
        return []
    live = []
    for path in sorted(RUN_DIR.glob("ocr_local_*.pid")):
        try:
            index = int(path.stem.rsplit("_", 1)[1])
            pid = int(path.read_text().strip())
        except (ValueError, OSError):
            path.unlink(missing_ok=True)
            continue
        if _alive(pid):
            live.append({"index": index, "pid": pid})
        else:
            path.unlink(missing_ok=True)
    return live


def start(count, *, api_url, token):
    """Bring the number of local readers up to `count`. Returns (started, [messages]).

    Idempotent in the direction that matters: asking for 4 when 2 are up starts 2, so a
    double-clicked button does not double the readers.
    """
    RUN_DIR.mkdir(exist_ok=True)
    have = {r["index"] for r in running()}
    started, notes = 0, []
    for index in range(count):
        if index in have:
            continue
        ok, note = _spawn(index, api_url=api_url, token=token)
        started += 1 if ok else 0
        notes.append(note)
    return started, notes


def _spawn(index, *, api_url, token):
    script = WORKSPACE_DIR / "ocr_client" / "run.sh"
    if not script.exists():
        return False, f"reader {index}: {script} is missing"

    child = dict(
        os.environ,
        OCR_API=api_url,
        OCR_TOKEN=token,
        PYTHONUNBUFFERED="1",
        # One thread per reader. Several tesseract processes each taking every core is the one
        # arrangement slower than doing nothing -- `ocr-desktop@.service` says the same, and
        # readers.py pins it too, so this is belt and braces.
        OMP_THREAD_LIMIT="1",
    )
    try:
        handle = open(log_file(index), "a", encoding="utf-8")
        handle.write(f"\n--- LOCAL OCR READER {index} STARTED "
                     f"{time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")
        handle.flush()
        proc = subprocess.Popen(
            ["bash", str(script)],
            cwd=str(WORKSPACE_DIR),
            env=child,
            stdin=subprocess.DEVNULL,
            stdout=handle,
            stderr=subprocess.STDOUT,
            # Its own process group, so stopping a reader cannot signal the console that
            # spawned it -- the crawl workers are started the same way for the same reason.
            preexec_fn=os.setsid if hasattr(os, "setsid") else None,
        )
        _pid_file(index).write_text(str(proc.pid))
        return True, f"reader {index} started (pid {proc.pid})"
    except Exception as exc:  # noqa: BLE001 - reported, never raised into a request
        return False, f"reader {index} failed to start: {exc}"


def stop_all():
    """Stop every local reader. Returns how many were signalled."""
    stopped = 0
    for reader in running():
        try:
            os.killpg(os.getpgid(reader["pid"]), signal.SIGTERM)
        except (OSError, ProcessLookupError):
            pass
        _pid_file(reader["index"]).unlink(missing_ok=True)
        stopped += 1
    return stopped
