"""
engine/worker.py

Standalone, fully isolated worker process for video analysis, OCR, computer vision,
LLM synthesis, and evidence report compilation.
Running in a decoupled OS subprocess guarantees that heavy C++ workloads (OpenCV, PyTorch,
ONNXRuntime, LibreOffice) never block FastAPI's uvicorn event loop or cause GIL starvation.
"""

import os
import sys
import json
import time
import logging
from pathlib import Path
from datetime import datetime, timezone

# Ensure project root is in sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

# Auto-load .env if present
if os.path.exists(".env"):
    try:
        with open(".env", "r", encoding="utf-8") as _env_f:
            for _line in _env_f:
                _line = _line.strip()
                if _line and not _line.startswith("#") and "=" in _line:
                    _k, _v = _line.split("=", 1)
                    os.environ.setdefault(_k.strip(), _v.strip().strip("'\""))
    except Exception:
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger("engine.worker")

from database import SessionLocal
from models import VideoTask, AnalysisSummary, VideoSegment
from extractframes import extractFrames
from engine.generate_evidence_report import generate_evidence_report
from engine.generate_docx_report import generate_docx_report
from engine.generate_html_report import generate_html_report


def run_worker(task_id: int, file_path: str):
    """Executes the complete video analysis and forensic report lifecycle in an isolated process."""
    db = SessionLocal()
    task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
    if not task:
        logger.error(f"Task #{task_id} not found in database. Exiting worker.")
        db.close()
        sys.exit(1)

    start_time_process = time.time()
    logger.info(f"Task #{task_id}: Commencing isolated worker processing pipeline on {file_path}")

    def update_progress(progress: float):
        try:
            task.progress = progress
            db.commit()
        except Exception as prog_err:
            logger.debug(f"Progress commit notice: {prog_err}")

    try:
        extractFrames(
            videoPath=file_path,
            progress_callback=update_progress,
            video_name=str(task_id)
        )

        output_dir = Path(f"outputs/{task_id}")

        def load_json_safe(filename):
            try:
                with open(output_dir / filename, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None

        def load_text_safe(filename):
            try:
                with open(output_dir / filename, "r", encoding="utf-8") as f:
                    return f.read()
            except Exception:
                return None

        metadata_dict = load_json_safe("metadata.json") or {}
        metadata_dict["final_summary"] = load_json_safe("final_summary.json")
        metadata_dict["betting_transaction_attribution"] = load_json_safe("betting_transaction_attribution.json")
        metadata_dict["final_summary_txt"] = load_text_safe("final_summary.txt")
        metadata_dict["betting_evidence"] = load_json_safe("betting_segment_evidence.json")
        metadata_dict["crawler_forensics"] = load_json_safe("crawler_forensics.json")

        segments_data = load_json_safe("segment_verdicts.json") or []

        all_banking_hits = set()
        all_crypto_hits = set()
        for seg in segments_data:
            for hit in seg.get("banking_hits", []):
                all_banking_hits.add(hit)
            for hit in seg.get("crypto_hits", []):
                all_crypto_hits.add(hit)

        metadata_dict["aggregated_banking_hits"] = list(all_banking_hits)
        metadata_dict["aggregated_crypto_hits"] = list(all_crypto_hits)

        # Clean up any previous records for this task if re-running
        db.query(AnalysisSummary).filter(AnalysisSummary.task_id == task_id).delete()
        db.query(VideoSegment).filter(VideoSegment.task_id == task_id).delete()

        # 1. Create AnalysisSummary
        summary = AnalysisSummary(
            task_id=task_id,
            final_verdict_report_txt=load_text_safe("final_verdict_report.txt"),
            betting_segment_scores=load_json_safe("betting_segment_scores.json"),
            crypto_betting_attribution=load_json_safe("crypto_betting_attribution.json"),
            metadata_json=metadata_dict
        )
        db.add(summary)

        # 2. Create VideoSegments
        if segments_data:
            for seg in segments_data:
                db_seg = VideoSegment(
                    task_id=task_id,
                    segment_index=seg.get("segment_index", 0),
                    start_time=seg.get("start_time", 0.0),
                    end_time=seg.get("end_time", 0.0),
                    qr_detected=seg.get("qr_detected", False),
                    banking_context=seg.get("banking_context", 0.0),
                    crypto_context=seg.get("crypto_context", 0.0),
                    transaction_likely=seg.get("transaction_likely", 0.0),
                    proof_frame_path=seg.get("proof_frame", ""),
                    ai_summary=seg.get("ai_summary", "")
                )
                db.add(db_seg)

        task.status = "complete"
        task.progress = 1.0
        task.completed_at = datetime.now(timezone.utc)
        task.processing_time_seconds = time.time() - start_time_process

        # Pre-generate DOCX, PDF, and HTML evidence reports
        try:
            generate_docx_report(str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id, complaint_date=getattr(task, "complaint_date", None))
            generate_evidence_report(output_dir=str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id)
            generate_html_report(str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id)
        except Exception as report_err:
            logger.warning(f"Report generation non-fatal notice: {report_err}")

        db.commit()
        logger.info(f"Task #{task_id}: Processing successfully completed in {task.processing_time_seconds:.1f}s.")

    except Exception as e:
        logger.error(f"Task #{task_id} failed with error: {e}", exc_info=True)
        task.status = "error"
        task.error_message = str(e)
        db.commit()
        db.close()
        sys.exit(1)
    finally:
        db.close()


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m engine.worker <task_id> <file_path>")
        sys.exit(1)

    t_id = int(sys.argv[1])
    f_path = sys.argv[2]
    run_worker(t_id, f_path)
