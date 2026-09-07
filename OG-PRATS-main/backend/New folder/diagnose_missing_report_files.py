"""Check every indexed report's stored file_path against what's actually
on disk -- read-only, changes nothing.

    python diagnose_missing_report_files.py
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.database.session import create_session_factory
from app.models.report_intelligence_document import ReportIntelligenceDocument


def main() -> None:
    settings = get_settings()
    configure_logging("WARNING")

    with create_session_factory()() as session:
        docs = session.scalars(
            select(ReportIntelligenceDocument).where(ReportIntelligenceDocument.is_duplicate.is_(False))
        ).all()

        print(f"\nTotal indexed (non-duplicate) reports: {len(docs)}\n")
        print(f"Configured CMS_REPORT_INTELLIGENCE_SOURCE_DIR: {settings.report_intelligence_source_dir}\n")

        present = 0
        missing = 0
        missing_samples = []
        for doc in docs:
            path = Path(doc.file_path)
            if path.is_file():
                present += 1
            else:
                missing += 1
                if len(missing_samples) < 15:
                    missing_samples.append((doc.report_name, str(path)))

        print(f"Files present on disk:  {present}")
        print(f"Files missing from disk: {missing}\n")

        if missing_samples:
            print("Sample missing files (stored path vs. reality):")
            for name, path in missing_samples:
                print(f"  {name!r}")
                print(f"    stored path: {path}")
                if settings.report_intelligence_source_dir:
                    matches = list(Path(settings.report_intelligence_source_dir).rglob(Path(path).name))
                    if matches:
                        print(f"    FOUND elsewhere under the source dir: {matches[0]}")
                    else:
                        print(f"    not found anywhere under {settings.report_intelligence_source_dir} either")
                print()

        if missing and present == 0:
            print("ALL files are missing at their stored paths -- this strongly suggests the")
            print("entire reports folder was moved, renamed, or CMS_REPORT_INTELLIGENCE_SOURCE_DIR")
            print("changed since these were indexed, rather than files being individually deleted.")
        elif missing and present > 0:
            print("Some files are missing, some are present -- this is more likely a partial")
            print("cleanup/reorganization, or these specific PDFs were genuinely removed.")


if __name__ == "__main__":
    main()