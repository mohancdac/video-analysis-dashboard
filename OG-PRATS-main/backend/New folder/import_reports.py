"""Convenience entry point for PDF report-intelligence ingestion.

Run from the `backend/` directory with the project's virtual environment active:

    python import_reports.py

This delegates to `app.modules.report_intelligence.ingest`, which reads
`CMS_REPORT_INTELLIGENCE_SOURCE_DIR` from the environment/`.env` file and indexes
every non-encrypted PDF found recursively under that directory.
"""

from app.modules.report_intelligence.ingest import main

if __name__ == "__main__":
    main()
