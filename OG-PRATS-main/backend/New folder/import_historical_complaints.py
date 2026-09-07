"""Convenience entry point for the one-time Historical Complaint Migration.

Run from the `backend/` directory with the project's virtual environment active:

    python import_historical_complaints.py "F:/path/to/Assignment_Status.xlsx"
    python import_historical_complaints.py "F:/path/to/Assignment_Status.xlsx" --sheet "Status - 06 August 2026"

This is a ONE-TIME migration utility, not the daily complaint creation
workflow. It imports the historical complaint register, extracts and
normalizes every investigation target into the Indicator registry, and maps
each Indicator against already-indexed Report Intelligence. A complaint is
always imported even when nothing can be linked — unresolved indicators
simply become Pending Mapping and are resolved later as more reports are
parsed.
"""

from app.modules.historical_migration.cli import main

if __name__ == "__main__":
    main()
