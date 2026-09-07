"""Re-verification scheduler entry point.

Run this periodically via Windows Task Scheduler (or cron on Linux) --
e.g. every hour. Each run finds every indicator due for a check right
now and processes them; indicators not yet due are left alone until
their own next_check_at arrives.

    python run_reverification.py

Deliberately NOT an in-process APScheduler thread inside the FastAPI app,
and deliberately NOT Celery/Redis -- no scheduler infrastructure existed
in this project before, and a simple "run this script on a timer" is the
smallest maintainable option for a single-machine intranet deployment.
If this ever needs to run from multiple machines/processes at once, the
duplicate-notification guard in engine.run_one_check (re-checks the
target's actual status at the moment of transition, not a stale read)
is the safety net -- but running this from more than one place
simultaneously was not something this design was built to require.
"""

from app.core.config import get_settings
from app.database.session import create_session_factory


def main() -> None:
    get_settings()
    session = create_session_factory()()
    try:
        from app.modules.reverification.engine import run_due_checks

        summary = run_due_checks(session)
        print(
            f"Re-verification run complete: {summary['checked']} checked, "
            f"{summary['recovered']} recovered, {summary['errors']} errors."
        )
    finally:
        session.close()


if __name__ == "__main__":
    main()
