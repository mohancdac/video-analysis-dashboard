"""
Process Manager for the Telegram Channel Crawler workers.

Supervises one background worker process *per account*. Each account is identified
by its Telethon session name; its process is tracked by a per-account PID file and
log file under run/. The account roster (name / phone / session_name) is read from
accounts.json at the workspace root; if that file is absent, a single account is
synthesized from config so single-worker setups keep working unchanged.
"""

import os
import pathlib
import sys
import json
import time
import signal
import subprocess
from pathlib import Path

#: The repository root. Two levels up from `crawler/adapters/`, the same way
#: `ocr_fleet` finds it — `run/` and `accounts.json` live there, and a wrong answer
#: here reports every worker as stopped rather than raising.
WORKSPACE_DIR = Path(__file__).resolve().parents[2]
RUN_DIR = WORKSPACE_DIR / "run"
ACCOUNTS_FILE = WORKSPACE_DIR / "accounts.json"


def _ensure_run_dir():
    RUN_DIR.mkdir(exist_ok=True)


#: The crawl worker, run as a module. A running worker is identified by its PID file, never
#: by matching this string in a command line, so it can move without breaking detection.
WORKER_MODULE = "crawler.presentation.cli.crawl_worker"


def _pid_file(session_name):
    return RUN_DIR / f"crawler_worker_{session_name}.pid"


def _log_file(session_name):
    return RUN_DIR / f"crawler_worker_{session_name}.log"


#: How much of a log to hand back on a cold read. The files reach 1.1 MB after a few hours,
#: so this is a seek from the end, never a read of the whole thing.
LOG_TAIL_BYTES = 64 * 1024
LOG_TAIL_LINES = 200
#: The most one incremental poll may return. A worker printing a long traceback must not be
#: able to hand the browser a megabyte; past this the reader skips forward and says so.
LOG_CHUNK_BYTES = 256 * 1024


def sessions_with_logs():
    """Session names that actually have a log file here.

    An allowlist, and the reason it is derived from the directory rather than from the roster:
    `_log_file` interpolates the session name straight into a path, so a caller-supplied name
    is a traversal waiting to happen. Matching against real files cannot leave `RUN_DIR`, and
    it also covers a session that has since been dropped from `accounts.json` but whose log is
    still the record of what it did.
    """
    if not RUN_DIR.exists():
        return set()
    return {p.name[len("crawler_worker_"):-len(".log")] for p in RUN_DIR.glob("crawler_worker_*.log")
            if not p.name.endswith(".prev.log")}


def tail_log(session_name, offset=None, *, max_bytes=LOG_CHUNK_BYTES):
    """New log output since `offset`, for tailing a running worker.

    `offset=None` is a cold read: the last `LOG_TAIL_BYTES` of the file, trimmed to whole
    lines. An offset reads only what has arrived since, so the cost is proportional to the new
    output rather than to the size of the log.

    Returns `lines`, the `offset` to send next time, and three flags a caller has to be able to
    tell apart: `rotated` (the file was replaced under us), `skipped` (more arrived than one
    poll may carry) and `missing` (there is no log yet).

    **The offset stops at the last newline, not at end of file.** A worker writes a line in
    more than one syscall, so a read can land mid-line; consuming that would return the tail of
    the line as a line of its own on the next poll, and the panel would show a message split
    across two rows with no way to tell it happened.
    """
    return tail_file(_log_file(session_name), offset, max_bytes=max_bytes)


def tail_file(path, offset=None, *, max_bytes=LOG_CHUNK_BYTES):
    """The same reader, over any log file.

    Split out so the OCR readers this console starts can be followed by the same code that
    follows a crawl worker. The partial-line rule is the part worth not writing twice.
    """
    path = pathlib.Path(path)
    if not path.exists():
        return {"lines": [], "offset": 0, "size": 0,
                "rotated": False, "skipped": False, "missing": True}

    size = path.stat().st_size
    rotated = offset is not None and size < offset
    skipped = False
    if offset is None or rotated:
        start = max(0, size - LOG_TAIL_BYTES)
        partial_first = start > 0        # the seek almost certainly landed mid-line
    else:
        start = offset
        partial_first = False
        if size - start > max_bytes:
            start = size - max_bytes
            partial_first = True
            skipped = True

    try:
        with open(path, "rb") as f:
            f.seek(start)
            data = f.read()
    except OSError as exc:
        return {"lines": [f"Could not read the log: {exc}"], "offset": offset or 0,
                "size": size, "rotated": rotated, "skipped": skipped, "missing": False}

    # Everything after the final newline is an unfinished line. Leave it in the file for the
    # next poll rather than reporting half of it.
    cut = data.rfind(b"\n") + 1
    consumed, data = cut, data[:cut]
    text = data.decode("utf-8", errors="replace")
    lines = text.split("\n")[:-1] if text else []
    if partial_first and lines:
        lines = lines[1:]
    if offset is None or rotated:
        lines = lines[-LOG_TAIL_LINES:]

    return {"lines": [line.rstrip("\r") for line in lines],
            "offset": start + consumed, "size": size,
            "rotated": rotated, "skipped": skipped, "missing": False}


def _run_file(session_name):
    # Records which run/output-folder a live worker is bound to (set at launch).
    return RUN_DIR / f"crawler_worker_{session_name}.run"


def _runtime_file(session_name):
    """The budgets a *live* worker is actually running with.

    The worker reads its resolve cap once at startup, so editing the cap in the Account
    Manager changes what the next start will use and nothing about the process running now.
    Without this the two are indistinguishable in the UI: the configured value is shown, the
    effective one is only discoverable by reading the log, and a worker can sit on a stale
    budget for days looking correctly configured. The worker writes this at startup; the
    Control Center compares it against the setting and says so when they differ.
    """
    return RUN_DIR / f"crawler_worker_{session_name}.runtime.json"


def write_worker_runtime(session_name, values):
    """Record a live worker's effective budgets. Best-effort: never breaks a crawl."""
    try:
        _ensure_run_dir()
        _runtime_file(session_name).write_text(json.dumps(values), encoding="utf-8")
    except (OSError, TypeError, ValueError):
        pass


def read_worker_runtime(session_name):
    """A live worker's effective budgets, or {} when it never wrote them."""
    try:
        return json.loads(_runtime_file(session_name).read_text(encoding="utf-8")) or {}
    except (OSError, ValueError):
        return {}


def get_python_executable():
    venv_py = WORKSPACE_DIR / ".venv" / "bin" / "python3"
    if venv_py.exists():
        return str(venv_py)
    return sys.executable


def load_accounts():
    """Reads the account roster. Falls back to a single config-derived account."""
    import config
    if ACCOUNTS_FILE.exists():
        try:
            with open(ACCOUNTS_FILE, "r", encoding="utf-8") as f:
                accounts = json.load(f)
            valid = []
            for acc in accounts:
                session_name = acc.get("session_name") or config.SESSION_NAME
                if not session_name:
                    continue
                valid.append({
                    "name": acc.get("name") or session_name,
                    "phone": acc.get("phone") or config.PHONE or "",
                    "session_name": session_name,
                })
            if valid:
                return valid
        except (ValueError, OSError) as exc:
            print(f"[process_manager] Ignoring accounts.json: {exc}")

    # Fallback: single account from config.
    return [{
        "name": config.SESSION_NAME or "crawler_session",
        "phone": config.PHONE or "",
        "session_name": config.SESSION_NAME or "crawler_session",
    }]


def is_session_authorized(session_name):
    """Cheap, non-blocking authorization check: the .session file exists and is non-empty.

    A true check would connect via Telethon, but that is deliberately out of scope here.
    """
    from crawler.adapters.telegram import account_manager
    session_path = pathlib.Path(account_manager.session_path(session_name) + ".session")
    try:
        return session_path.exists() and session_path.stat().st_size > 0
    except OSError:
        return False


def _pid_alive(pid):
    """True only if the pid is a live process. Zombies (a crashed worker not yet reaped
    by its parent) still pass os.kill(pid, 0), so treat 'Z' state as dead on Linux."""
    try:
        os.kill(pid, 0)
    except (OSError, ProcessLookupError):
        return False
    try:
        with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
            # state is the first token after the ")" that closes comm
            state = f.read().rsplit(")", 1)[-1].split()[0]
        if state == "Z":
            return False
    except (OSError, IndexError):
        pass  # /proc unavailable (non-Linux) — fall back to the os.kill result
    return True


def get_worker_status(session_name):
    """Returns status info for one account's background worker."""
    status = {
        "session_name": session_name,
        "running": False,
        "pid": None,
        "uptime": None,
        "log_tail": [],
        "authorized": is_session_authorized(session_name),
        "run": None,
        # Budgets the live process is actually using, as opposed to what is configured for
        # its next start. Empty when the worker is stopped or predates this file.
        "runtime": {},
    }

    pid_file = _pid_file(session_name)
    run_file = _run_file(session_name)
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text().strip())
            if not _pid_alive(pid):  # dead or zombie → treat as stopped
                raise ProcessLookupError(pid)
            status["running"] = True
            status["pid"] = pid
            status["uptime"] = int(time.time() - pid_file.stat().st_mtime)
            if run_file.exists():
                status["run"] = run_file.read_text(encoding="utf-8").strip() or None
            status["runtime"] = read_worker_runtime(session_name)
        except (ValueError, OSError, ProcessLookupError):
            # Stale PID file — clean it up.
            for f in (pid_file, run_file, _runtime_file(session_name)):
                try:
                    f.unlink()
                except OSError:
                    pass

    # Seeks from the end rather than reading the file. This ran `readlines()` over every
    # account's log on every call to build a 60-line tail; the live logs are 1.1 MB each, so
    # one Control Center load read about 4 MB and split it into lines to throw all but 240
    # away.
    status["log_tail"] = tail_log(session_name)["lines"][-60:]

    return status


def get_all_worker_statuses():
    """Returns a status dict per account in the roster, enriched with roster metadata."""
    statuses = []
    for acc in load_accounts():
        st = get_worker_status(acc["session_name"])
        st["name"] = acc["name"]
        st["phone"] = acc["phone"]
        statuses.append(st)
    return statuses


def start_worker(session_name, phone=None, run="default"):
    """Starts a background worker for one account, bound to a run/output folder.

    The run is passed both as a CLI arg and an env var and is immutable for the worker
    process, so switching the viewed run in the UI never redirects this worker's writes.
    Returns (ok, message).
    """
    current = get_worker_status(session_name)
    if current["running"]:
        return False, f"Worker '{session_name}' is already running (PID: {current['pid']})"

    _ensure_run_dir()
    run = run or "default"
    python_bin = get_python_executable()
    # `-m`, not a script path: the worker is a module inside the package, and running it as
    # one is what lets it import `crawler.*` without depending on the working directory.
    cmd = [python_bin, "-m", WORKER_MODULE, "--session", session_name, "--run", run]
    if phone:
        cmd += ["--phone", phone]

    # PYTHONUNBUFFERED so the worker's prints flush live to the log (UI log-tail is live).
    child_env = dict(os.environ, CRAWLER_RUN=run, PYTHONUNBUFFERED="1")
    pid_file = _pid_file(session_name)
    log_file = _log_file(session_name)

    try:
        log_fd = open(log_file, "a", encoding="utf-8")
        log_fd.write(f"\n--- WORKER '{session_name}' LAUNCHED AT {time.strftime('%Y-%m-%d %H:%M:%S')} (run: {run}) ---\n")
        log_fd.flush()

        proc = subprocess.Popen(
            cmd,
            cwd=str(WORKSPACE_DIR),
            env=child_env,
            stdin=subprocess.DEVNULL,   # never block on an interactive login prompt
            stdout=log_fd,
            stderr=subprocess.STDOUT,
            preexec_fn=os.setsid if hasattr(os, "setsid") else None,
        )

        pid_file.write_text(str(proc.pid))
        _run_file(session_name).write_text(run, encoding="utf-8")
        return True, f"Worker '{session_name}' started (PID: {proc.pid}, run: {run})"
    except Exception as e:
        return False, f"Failed to start worker '{session_name}': {e}"


def _oneshot_log_file(session_name):
    return RUN_DIR / f"oneshot_worker_{session_name}.log"


def start_oneshot_worker(session_name, run, task_id, phone=None):
    """Runs ONE queued task in a short-lived worker, then the process exits by itself.

    For the Investigation page's "fetch more messages": the analyst wants that channel pulled
    now, and requiring them to go start a full crawl worker (which would then drain the whole
    queue and spend the account's resolve budget) is the wrong trade for a single request.

    Deliberately does NOT write a pid file. A pid file would make get_worker_status() report
    this session as "running" and block start_worker() for it, and the task's own DB status
    (PENDING → CLAIMED → DONE/FAILED) is the real progress signal anyway.

    **CAUTION: never start one for a session whose worker is already running.** This used to
    say the opposite — that it was safe, because both processes claim through Postgres and a
    task can only be claimed once. That is true of the queue and false of Telegram: a Telethon
    session is a SQLite database, and a second process opening it dies on
    `sqlite3.OperationalError: database is locked` before it reaches the queue at all. Observed
    2026-08-11. The failure is quiet from the outside — the process exits, the task stays
    PENDING, and the only record is the one-shot log.

    Callers must check `get_worker_status(session)["running"]` first and simply wait: a running
    worker claims a FETCH_HISTORY within seconds, because FETCH_HISTORY outranks everything
    else at the same origin. The API's worker-start handler does that.
    """
    _ensure_run_dir()
    run = run or "default"
    cmd = [get_python_executable(), "-m", WORKER_MODULE,
           "--session", session_name, "--run", run, "--task-id", str(task_id)]
    if phone:
        cmd += ["--phone", phone]
    child_env = dict(os.environ, CRAWLER_RUN=run, PYTHONUNBUFFERED="1")

    try:
        log_fd = open(_oneshot_log_file(session_name), "a", encoding="utf-8")
        log_fd.write(f"\n--- ONE-SHOT '{session_name}' task {task_id} AT "
                     f"{time.strftime('%Y-%m-%d %H:%M:%S')} (run: {run}) ---\n")
        log_fd.flush()
        proc = subprocess.Popen(
            cmd, cwd=str(WORKSPACE_DIR), env=child_env,
            stdin=subprocess.DEVNULL,      # never block on an interactive login prompt
            stdout=log_fd, stderr=subprocess.STDOUT,
            preexec_fn=os.setsid if hasattr(os, "setsid") else None,
        )
        return True, f"Started `{session_name}` for task {task_id} (PID {proc.pid})."
    except Exception as e:
        return False, f"Could not start a worker for task {task_id}: {e}"


def oneshot_log_tail(session_name, lines=25):
    """Last lines of the one-shot log, so the page can show what actually happened."""
    path = _oneshot_log_file(session_name)
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return [ln.rstrip() for ln in f.readlines()[-lines:]]
    except OSError as e:
        return [f"Error reading log: {e}"]


def _wait_for_exit(pid, seconds):
    """Poll until the process is gone, up to `seconds`. Returns True if it exited.

    Polling rather than a flat sleep: an ordinary stop then costs the few hundred milliseconds
    the worker actually needs, not the worst case.
    """
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            os.kill(pid, 0)
        except OSError:
            return True
        time.sleep(0.1)
    return False


def stop_worker(session_name):
    """Stops one account's background worker. Returns (ok, message)."""
    status = get_worker_status(session_name)
    if not status["running"] or not status["pid"]:
        return False, f"Worker '{session_name}' is not currently running."

    pid = status["pid"]
    pid_file = _pid_file(session_name)
    log_file = _log_file(session_name)
    try:
        if hasattr(os, "killpg"):
            os.killpg(os.getpgid(pid), signal.SIGINT)
        else:
            os.kill(pid, signal.SIGINT)

        # The worker's shutdown hands its in-flight claim back, which is a fresh database
        # connection and a round trip. One second was enough only because that release had
        # never actually run; give it room now that it does. It costs this long only when a
        # worker is genuinely wedged.
        _wait_for_exit(pid, seconds=5)

        # Escalate to SIGKILL if it did not exit.
        try:
            os.kill(pid, 0)
            if hasattr(os, "killpg"):
                os.killpg(os.getpgid(pid), signal.SIGKILL)
            else:
                os.kill(pid, signal.SIGKILL)
        except OSError:
            pass

        for f in (pid_file, _run_file(session_name), _runtime_file(session_name)):
            if f.exists():
                f.unlink()

        if log_file.exists():
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"\n--- WORKER '{session_name}' STOPPED AT {time.strftime('%Y-%m-%d %H:%M:%S')} ---\n")

        return True, f"Worker '{session_name}' (PID {pid}) stopped."
    except Exception as e:
        return False, f"Error stopping worker '{session_name}': {e}"


def start_all(run="default"):
    """Starts a worker (bound to `run`) for every rostered account not already running."""
    results = []
    for acc in load_accounts():
        ok, msg = start_worker(acc["session_name"], acc["phone"] or None, run)
        results.append((acc["session_name"], ok, msg))
    return results


def stop_all():
    """Stops every running rostered worker."""
    results = []
    for acc in load_accounts():
        ok, msg = stop_worker(acc["session_name"])
        results.append((acc["session_name"], ok, msg))
    return results
