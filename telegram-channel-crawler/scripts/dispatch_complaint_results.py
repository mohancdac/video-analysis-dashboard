#!/usr/bin/env python
"""Push every finished complaint result to the complaint-tracking tool, once, then exit.

Run by a systemd **timer**, every minute -- see `deploy/complaint-dispatch.*`. Not a daemon:
there is no process to supervise, no loop to leak, and a crash costs one missed minute rather
than a dead service nobody notices. The same reasoning as a cron job, with the systemd
scheduling the rest of this deployment already uses.

**Unset `COMPLAINT_CALLBACK_URL` means the feature is off** and this exits at once. A
deployment nobody has given a URL must not half-work: a loop against an empty string would
count attempts, widen its backoff and dead-letter every result, and the console would then
show real failures for a system that was never switched on.

    .venv/bin/python scripts/dispatch_complaint_results.py --dry-run
    .venv/bin/python scripts/dispatch_complaint_results.py

`--dry-run` reads, decides, renders, and writes nothing at all -- not the callback, not the
outbox row. Nothing about a target's state is stored anywhere, so it is safe against live data
at any time.
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from crawler.adapters.notify.complaint_callback import ComplaintCallback, ReportFile  # noqa: E402
from crawler.application import complaint_delivery_use_case as complaint_delivery, complaint_intake_use_case as complaint_intake# noqa: E402
from crawler.domain.entities.service import ServiceClient  # noqa: E402
from crawler.presentation.api import deps  # noqa: E402
from crawler.presentation.api.routes import reports  # noqa: E402

#: Who the audit row names. A service rather than a person, and its own name rather than the
#: filing tool's: the tool asked for the channel, this job is what sent the answer back, and an
#: audit row that blamed them for our delivery would be the wrong record.
DISPATCHER = ServiceClient(service_id=0, name="complaint-dispatch")

#: `pg_try_advisory_lock`, so two runs cannot overlap -- a minute is short and a run holding a
#: slow callback can outlive it. Returns rather than waits: the next minute is soon enough, and
#: a queue of dispatchers all sending the same result is exactly what must not happen.
LOCK_KEY = 0x0C0FFEE

#: What goes on the wire. Word, because their analysts open it, annotate it and attach it to
#: their own filing -- an HTML file is a page, not a document somebody can work in.
#:
#: This is the whole switch. The file part carries its own filename and content type from the
#: renderer's `EXTENSION` and `MIME`, so their handler sees a different attachment and nothing
#: else: no second body shape, no change at their end. That is what the multipart shape was
#: chosen for.
#:
#: The document itself is unchanged either way -- `DocxRenderer` re-renders the same HTML
#: string `build_report_html` produces, so what they receive carries the same sections, in the
#: same order, as the report the console shows.
FORMAT = "docx"


class _DryRun:
    """A sender that says what it would have sent and reports success without sending."""

    def __init__(self):
        self.sent = []

    def send(self, *, complaint_number, channel, status, report=None, error=None, job_id=None):
        self.sent.append((complaint_number, channel, status))
        print(f"[dry-run] complaint {complaint_number} {channel}: {status}"
              f"{'' if report is None else f' + {len(report.content)} bytes'}"
              f"{'' if not error else f' ({error})'}")
        # False, so nothing is recorded as delivered and a real run still owes it. A dry run
        # that wrote `delivered_at` would silently cancel the delivery it was rehearsing.
        return False, None, "dry run"


class _NoWrites:
    """The outbox, readable, with every write dropped.

    A dry run that reported "would have sent" and then recorded a failed attempt would count
    an attempt nobody made, widen the backoff and, five rehearsals in, dead-letter a result
    that was never once sent. Found by running the real thing: `--dry-run` wrote two rows.
    """

    def __init__(self, inner):
        self._inner = inner

    def outstanding(self, *, limit=200):
        return self._inner.outstanding(limit=limit)

    def delivered(self, *a, **kw):
        pass

    def failed(self, *a, **kw):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="decide and render, send nothing, record nothing")
    ap.add_argument("--limit", type=int, default=200,
                    help="how many owed results to consider in one pass")
    args = ap.parse_args()

    url = config.COMPLAINT_CALLBACK_URL
    if not url and not args.dry_run:
        print("COMPLAINT_CALLBACK_URL is not set; complaint results are not being pushed.")
        return 0

    sender = _DryRun() if args.dry_run else ComplaintCallback(
        url, token=config.COMPLAINT_CALLBACK_TOKEN or None)

    with deps.complaint_delivery() as (complaints, deliveries, repos, audit):
        with deps.registry_connection() as reg:
            reg.autocommit = True
            with reg.cursor() as cur:
                cur.execute("SELECT pg_try_advisory_lock(%s)", (LOCK_KEY,))
                if not cur.fetchone()[0]:
                    print("another dispatcher is running; nothing to do")
                    return 0
            try:
                summary = complaint_delivery.deliver_pending(
                    DISPATCHER, deps.RUN, complaints=complaints,
                    deliveries=_NoWrites(deliveries) if args.dry_run else deliveries,
                    sender=sender, limit=args.limit,
                    build_report=_report_builder(complaints, repos, audit),
                    audit=None if args.dry_run else audit)
            finally:
                with reg.cursor() as cur:
                    cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK_KEY,))

    if args.dry_run:
        # A dry run never lands anything, so its `failed` count is the number it WOULD have
        # sent. Printing that as "failed" reads as an outage that did not happen.
        print(f"would send {summary['failed']}, not ready {summary['skipped']}")
    else:
        print(f"sent {summary['sent']}, failed {summary['failed']}, "
              f"not ready {summary['skipped']}")
    return 0


def _report_builder(complaints, repos, audit):
    """Render the report for one channel, as the file part of a callback.

    **The same path the API serves**, through `complaint_report`: the complaint scoping is
    re-checked, the document says which complaint it was issued for, and the audit row is
    written. A renderer here that walked the case file itself would be a second definition of
    the report, and the two would drift where nobody could see it.
    """
    renderer = reports.renderer_for(FORMAT)

    def build(complaint_number, channel_id):
        body = complaint_intake.complaint_report(
            DISPATCHER, deps.RUN, complaint_number=complaint_number, channel_id=channel_id,
            complaints=complaints,
            build_case=lambda: reports.build_case(repos, channel_id),
            renderer=renderer, audit=audit, logos=reports.letterhead())
        return ReportFile(
            content=body if isinstance(body, bytes) else body.encode("utf-8"),
            filename=f"complaint-{complaint_number}-channel-{channel_id}."
                     f"{renderer.EXTENSION}",
            mime=renderer.MIME)

    return build


if __name__ == "__main__":
    raise SystemExit(main())
