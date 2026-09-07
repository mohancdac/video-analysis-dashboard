"""Convenience entry point for password-protected PDF report-intelligence ingestion.

Run from the `backend/` directory with the project's virtual environment active:

    python import_password_protected_reports.py

This delegates to `app.modules.report_intelligence.ingest.main_password_protected`,
which reads `CMS_REPORT_INTELLIGENCE_PASSWORD_WORKBOOK` from the environment/`.env`
file, processes every row of that workbook whose `Password Verification` column
reads `Correct`, decrypts the referenced PDF with its `Generated Password`, and
indexes it through the same extraction pipeline used for non-encrypted PDFs.
"""

from app.modules.report_intelligence.ingest import main_password_protected

if __name__ == "__main__":
    main_password_protected()
