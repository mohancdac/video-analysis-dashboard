"""Clean up website Work Items created by the domain-extraction bug.

Their Evidence API's `domains`/`urls` entries turned out to be objects
({"value": "wa.link", "mentions": 156, ...}), not plain strings -- their
own sample response only showed EMPTY arrays, so this was never seen
until real data exposed it. Every entry was being str()'d whole,
producing a "website" whose URL is literally the Python dict's repr:

    https://{'value': 'wa.link', 'mentions': 156, 'first_msg': 63181, ...}

That is now fixed in telegram_evidence_service.py. This script removes
the garbage rows it already created, and resets the source Telegram
job's evidence_fetched_at so "Fetch Evidence" can be re-run on it
cleanly -- this time extracting the real domains.

Identifies a garbage row by its target_url containing "{'value'" or
"{\"value\"" -- the one substring a real domain or URL can never contain,
and exactly what every affected row shares.

USAGE
    python scripts/cleanup_garbage_evidence_websites.py            # preview
    python scripts/cleanup_garbage_evidence_websites.py --apply    # commit

Safe to re-run: a second pass finds nothing once the first has applied.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import or_, select  # noqa: E402

from app.database.session import create_session_factory  # noqa: E402
from app.models.external_processing_job import ExternalProcessingJob  # noqa: E402
from app.models.investigation_target import InvestigationTarget  # noqa: E402


def run(*, apply: bool) -> None:
    session = create_session_factory()()
    try:
        garbage = session.scalars(
            select(InvestigationTarget).where(
                InvestigationTarget.platform == "website",
                InvestigationTarget.deleted_at.is_(None),
                or_(
                    InvestigationTarget.target_url.ilike("%{'value'%"),
                    InvestigationTarget.target_url.ilike('%{"value"%'),
                ),
            )
        ).all()

        if not garbage:
            print("No garbage Work Items found -- nothing to clean up.")
            session.rollback()
            return

        print(f"{len(garbage)} garbage Work Item(s) found:\n")
        source_job_ids: set = set()
        for target in garbage:
            print(f"   WI-{str(target.id)[:8]}  {target.target_url[:90]}")
            if target.discovered_from_target_id:
                source_job = session.scalar(
                    select(ExternalProcessingJob).where(
                        ExternalProcessingJob.investigation_target_id == target.discovered_from_target_id,
                        ExternalProcessingJob.service == "telegram_scraper",
                    )
                )
                if source_job is not None:
                    source_job_ids.add(source_job.id)

        job_rows = session.scalars(
            select(ExternalProcessingJob).where(
                ExternalProcessingJob.investigation_target_id.in_([t.id for t in garbage])
            )
        ).all()
        print(f"\nAssociated external_processing_jobs rows (skip records) to remove: {len(job_rows)}")
        print(f"Source Telegram job(s) whose evidence_fetched_at will be RESET, so Fetch Evidence can re-run cleanly: {len(source_job_ids)}")

        if apply:
            for job in job_rows:
                session.delete(job)
            for target in garbage:
                session.delete(target)
            for job_id in source_job_ids:
                source_job = session.get(ExternalProcessingJob, job_id)
                if source_job is not None:
                    source_job.evidence_fetched_at = None
                    source_job.evidence_url_count = None
            session.commit()
            print("\nCleaned up. Click 'Fetch Evidence' again on the affected Telegram rows to re-extract correctly.")
        else:
            session.rollback()
            print("\nDRY RUN -- nothing was saved. Re-run with --apply to commit.")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="Actually commit the changes (default is a dry run).")
    run(apply=parser.parse_args().apply)
