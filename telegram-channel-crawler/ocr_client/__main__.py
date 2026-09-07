"""The desktop loop: claim, read, submit, repeat.

    python -m ocr_client --api https://cdac-Latitude-5430/ocr --token <token>

Everything it needs is on the command line or in the environment; there is no state file and
no local database. That is deliberate rather than minimal: if this process dies mid-batch, the
leases simply expire and the server hands those blobs to somebody else. Keeping state here
would create a second place for the queue to be wrong.

Shutdown is graceful on SIGINT and SIGTERM — it finishes the image in hand and stops, rather
than abandoning a batch mid-flight. The abandoned work would come back on lease expiry anyway,
but waiting ten minutes for something a clean exit could have reported is a poor trade when
the alternative costs one signal handler.
"""

import argparse
import os
import signal
import sys
import time
from pathlib import Path

from ocr_client.api import OcrApi, OcrApiError, OcrAuthError
from ocr_client.readers import ReaderUnavailable, TesseractReader

#: How long to wait after finding the queue empty. Long enough not to hammer the server with a
#: dozen idle desktops, short enough that work does not sit for minutes after a crawl.
IDLE_SECONDS = 20

#: After a connection failure. Separate from the idle wait: an unreachable server should be
#: retried patiently, whereas an empty queue is normal.
ERROR_SECONDS = 60

#: Shipped next to this package by the download, so a fresh desktop verifies the server out of
#: the box without anyone installing a certificate.
DEFAULT_CA = Path(__file__).resolve().parent / "crawler-console.crt"

_stopping = False


def _handle_signal(signum, frame):
    global _stopping
    _stopping = True
    print(f"\n[ocr] signal {signum} — finishing the current image, then stopping.", flush=True)


def build_parser():
    parser = argparse.ArgumentParser(
        prog="ocr_client",
        description="Read images for the Telegram channel crawler. Pulls work from the "
                    "server whenever this machine is on; stop it any time.")
    parser.add_argument("--api", default=os.getenv("OCR_API"),
                        help="Base URL, e.g. https://cdac-Latitude-5430/ocr  [env OCR_API]. Use the hostname, not an IP: the server's address is a DHCP lease and the certificate does not cover a new one.")
    parser.add_argument("--token", default=os.getenv("OCR_TOKEN"),
                        help="This desktop's token, issued from the Control Center "
                             "[env OCR_TOKEN]")
    parser.add_argument("--ca", default=os.getenv("OCR_CA"),
                        help=f"Server certificate to trust. Defaults to the bundled "
                             f"{DEFAULT_CA.name}; pass 'system' to use the OS trust store.")
    parser.add_argument("--batch", type=int, default=int(os.getenv("OCR_BATCH", "20")),
                        help="Images per claim (default 20; the server caps it).")
    parser.add_argument("--langs", default=os.getenv("OCR_LANGS", "eng"),
                        help="Tesseract languages, e.g. eng or eng+hin (default eng).")
    parser.add_argument("--idle", type=int, default=int(os.getenv("OCR_IDLE", IDLE_SECONDS)),
                        help="Seconds to wait when the queue is empty.")
    parser.add_argument("--once", action="store_true",
                        help="Do one batch and exit. For testing a new desktop.")
    return parser


def resolve_ca(value):
    """Which certificate bundle to verify against.

    'system' is an explicit opt-out for a server that has a properly issued certificate. There
    is deliberately no option that disables verification: this client sends a bearer token on
    every claim, and a flag to send it to anything that answers is not a flag worth having.
    """
    if value == "system":
        return None
    if value:
        return value
    return str(DEFAULT_CA) if DEFAULT_CA.exists() else None


def process_batch(api, reader, tasks):
    """Read each blob and report. Returns (done, failed)."""
    done = failed = 0
    for task in tasks:
        if _stopping:
            break
        sha = task.get("sha256")
        if not sha:
            continue
        short = sha[:12]
        try:
            data = api.blob(sha)
        except OcrApiError as exc:
            print(f"[ocr] {short}… could not fetch: {exc}", flush=True)
            failed += 1
            continue

        if data is None:
            # The server has the row but not the bytes. Reporting it rather than retrying
            # locally lets the queue mark it and move on, instead of every desktop in turn
            # discovering the same missing blob.
            api.report_failure(sha, "the server no longer has these bytes")
            failed += 1
            continue

        try:
            findings = reader.read(data)
        except Exception as exc:  # noqa: BLE001 - one bad image must not stop the desktop
            print(f"[ocr] {short}… unreadable: {exc}", flush=True)
            api.report_failure(sha, str(exc))
            failed += 1
            continue

        accepted = api.submit(sha, findings, engine=reader.name)
        chars = sum(len(f.get("text", "")) for f in findings)
        if accepted:
            done += 1
            print(f"[ocr] {short}… {chars} chars", flush=True)
        else:
            # The lease lapsed while we were working and another desktop owns it now. Expected
            # under load; the work is not lost, it is simply somebody else's.
            print(f"[ocr] {short}… lease lapsed, discarded", flush=True)
    return done, failed


def main(argv=None):
    args = build_parser().parse_args(argv)
    if not args.api or not args.token:
        build_parser().print_usage(sys.stderr)
        print("\nBoth --api and --token are required (or OCR_API / OCR_TOKEN).",
              file=sys.stderr)
        return 2

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    reader = TesseractReader(languages=args.langs)
    try:
        version = reader.check()
    except ReaderUnavailable as exc:
        # Checked once, at startup. A desktop that claimed work and failed every task would
        # burn the retry budget on blobs that are perfectly readable elsewhere.
        print(f"[ocr] {exc}", file=sys.stderr)
        return 1

    api = OcrApi(args.api, args.token, ca_bundle=resolve_ca(args.ca))
    print(f"[ocr] {version} · languages={args.langs} · server={args.api}", flush=True)

    totals = [0, 0]
    while not _stopping:
        try:
            tasks = api.claim(args.batch)
        except OcrAuthError as exc:
            print(f"[ocr] {exc}", file=sys.stderr)
            return 1
        except OcrApiError as exc:
            print(f"[ocr] server unreachable ({exc}); retrying in {ERROR_SECONDS}s",
                  file=sys.stderr, flush=True)
            _sleep(ERROR_SECONDS)
            continue

        if not tasks:
            if args.once:
                print("[ocr] queue empty.", flush=True)
                break
            _sleep(args.idle)
            continue

        print(f"[ocr] claimed {len(tasks)}", flush=True)
        try:
            done, failed = process_batch(api, reader, tasks)
        except OcrAuthError as exc:
            print(f"[ocr] {exc}", file=sys.stderr)
            return 1
        except OcrApiError as exc:
            print(f"[ocr] lost the server mid-batch ({exc}); the leases will expire and this "
                  f"work will be reissued", file=sys.stderr, flush=True)
            _sleep(ERROR_SECONDS)
            continue

        totals[0] += done
        totals[1] += failed
        if args.once:
            break

    print(f"[ocr] stopped. {totals[0]} read, {totals[1]} failed this session.", flush=True)
    return 0


def _sleep(seconds):
    """Sleep in short steps so a stop signal is noticed promptly."""
    for _ in range(int(seconds)):
        if _stopping:
            return
        time.sleep(1)


if __name__ == "__main__":
    sys.exit(main())
