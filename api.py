import os
import csv
import tempfile
import json
import time
from pathlib import Path
from fastapi import FastAPI, UploadFile, File, BackgroundTasks, Depends
from fastapi.responses import JSONResponse, FileResponse
import re
from engine.generate_html_report import generate_html_report
from engine.generate_docx_report import generate_docx_report, build_report_id
from engine.generate_evidence_report import generate_evidence_report
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from datetime import datetime, timezone

from extractframes import extractFrames
from database import SessionLocal, get_db
from models import VideoTask, AnalysisSummary, VideoSegment
from pydantic import BaseModel
from typing import Optional, List, Union
from crawler import crawl_and_record
from integration import push_evidence_to_cms, send_web_investigator_callback, get_callback_history
import collections
import contextvars
from datetime import datetime, timezone
import shutil
from urllib.parse import urlparse
import asyncio
from fastapi.middleware.cors import CORSMiddleware
import logging
from domain import VideoTaskEntity, ProofFrameEntity
from use_cases import CrawlWebpageUseCase, AnalyzeVideoUseCase, GenerateReportUseCase
from infrastructure import (
    PlaywrightCrawlerAdapter,
    TesseractVisionAdapter,
    GeminiLLMAdapter,
    ReportGeneratorAdapter,
    SQLAlchemyTaskRepository
)

logger = logging.getLogger(__name__)

# --- Clean Architecture Dependency Injection Container ---
task_repository = SQLAlchemyTaskRepository()
crawler_adapter = PlaywrightCrawlerAdapter()
vision_adapter = TesseractVisionAdapter()
llm_adapter = GeminiLLMAdapter()
report_adapter = ReportGeneratorAdapter()

crawl_use_case = CrawlWebpageUseCase(crawler_service=crawler_adapter, task_repo=task_repository)
analyze_use_case = AnalyzeVideoUseCase(
    vision_engine=vision_adapter,
    llm_service=llm_adapter,
    report_generator=report_adapter,
    task_repo=task_repository
)
generate_report_use_case = GenerateReportUseCase(report_generator=report_adapter, task_repo=task_repository)

# --- Live Telemetry Log Streaming Setup ---
current_task_id_var: contextvars.ContextVar[Optional[int]] = contextvars.ContextVar("current_task_id", default=None)
TASK_LOGS = collections.defaultdict(lambda: collections.deque(maxlen=600))
GLOBAL_LOGS = collections.deque(maxlen=600)

class InMemoryTelemetryHandler(logging.Handler):
    """
    Captures log records in-memory per task (and globally)
    so they can be streamed in real time to the Streamlit UI and status polling endpoints.
    """
    def emit(self, record: logging.LogRecord):
        try:
            msg = self.format(record)
            entry = {
                "time": datetime.now().strftime("%H:%M:%S"),
                "level": record.levelname,
                "source": record.name,
                "message": msg
            }
            task_id = current_task_id_var.get()
            if task_id is not None:
                TASK_LOGS[task_id].append(entry)
            GLOBAL_LOGS.append(entry)
        except Exception:
            self.handleError(record)

telemetry_handler = InMemoryTelemetryHandler()
telemetry_handler.setLevel(logging.INFO)
formatter = logging.Formatter('%(message)s')
telemetry_handler.setFormatter(formatter)
logging.getLogger().addHandler(telemetry_handler)
# Ensure root logger captures INFO
if logging.getLogger().getEffectiveLevel() > logging.INFO:
    logging.getLogger().setLevel(logging.INFO)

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

CRAWLER_STATES = {}  # task_id -> {"status": "running" | "waiting_for_otp", "otp_code": None, "event": asyncio.Event()}

app = FastAPI(title="Video Intel Dashboard API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount the outputs directory so Streamlit can fetch the images via URL
os.makedirs("outputs", exist_ok=True)
app.mount("/outputs", StaticFiles(directory="outputs"), name="outputs")
os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

@app.get("/health")
@app.get("/healthz")
def health_check():
    return {"status": "ok", "service": "Video Intel Dashboard API"}

@app.on_event("startup")
def clean_stale_tasks_on_startup():
    """Marks any leftover 'processing' tasks as interrupted if the server restarted."""
    try:
        db = SessionLocal()
        stale = db.query(VideoTask).filter(VideoTask.status == "processing").all()
        if stale:
            logger.info(f"Cleaning up {len(stale)} stale processing tasks from previous session.")
            for t in stale:
                t.status = "error"
                t.error_message = "Server restarted while task was processing."
            db.commit()
        db.close()
    except Exception as e:
        logger.warning(f"Could not clean stale tasks on startup: {e}")

    # Launch 4-hour scheduled background seed sync worker
    asyncio.create_task(periodic_seed_sync_worker())

async def periodic_seed_sync_worker():
    """Background daemon running every 4 hours to auto-sync seed accounts from Google Sheets."""
    from engine.sheet_sync import sync_seed_accounts_from_sheet, load_sync_config
    await asyncio.sleep(5)
    while True:
        try:
            cfg = load_sync_config()
            if cfg.get("auto_sync", True) and cfg.get("sheet_url"):
                logger.info("[Auto-Sync] Executing 4-hour scheduled Google Sheet seed account check...")
                sync_seed_accounts_from_sheet(cfg.get("sheet_url"), force=False)
        except Exception as e:
            logger.warning(f"[Auto-Sync] Scheduled seed sync error: {e}")
        
        cfg = load_sync_config()
        interval_secs = max(300, int(cfg.get("interval_hours", 4) * 3600))
        await asyncio.sleep(interval_secs)


def start_similarity_check(task_id: int):
    """After a crawl: compare the collector's data for it with every website in the similarity DB, in a
    background thread (never blocks or fails the crawl/video pipeline). Result: GET /tasks/{id}/similarity."""
    def job():
        from similarity_check.pipeline import on_crawl_finished
        on_crawl_finished(task_id)
    asyncio.get_running_loop().run_in_executor(None, job)


def process_video_background(task_id: int, file_path: str):
    """Background task to process the video and store results in DB."""
    current_task_id_var.set(task_id)
    db = SessionLocal()
    task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
    if not task:
        db.close()
        return

    start_time_process = time.time()
    logger.info(f"Task #{task_id}: Commencing backend processing pipeline on {file_path}")
    
    def update_progress(progress: float):
        task.progress = progress
        db.commit()

    try:
        # Pass the task_id as a string to match folder generation expectations
        extractFrames(
            videoPath=file_path, 
            progress_callback=update_progress, 
            video_name=str(task_id)
        )
        
        # After extraction, read the JSON files and store in the DB
        output_dir = Path(f"outputs/{task_id}")
        
        def load_json_safe(filename):
            try:
                with open(output_dir / filename, "r") as f:
                    return json.load(f)
            except:
                return None
                
        def load_text_safe(filename):
            try:
                with open(output_dir / filename, "r") as f:
                    return f.read()
            except:
                return None

        # Build composite metadata object to store loose files
        metadata_dict = load_json_safe("metadata.json") or {}
        metadata_dict["final_summary"] = load_json_safe("final_summary.json")
        metadata_dict["betting_transaction_attribution"] = load_json_safe("betting_transaction_attribution.json")
        metadata_dict["final_summary_txt"] = load_text_safe("final_summary.txt")
        metadata_dict["betting_evidence"] = load_json_safe("betting_segment_evidence.json")
        metadata_dict["crawler_forensics"] = load_json_safe("crawler_forensics.json")

        segments_data = load_json_safe("segment_verdicts.json") or []
        
        # Aggregate keyword hits across all segments to avoid DB schema changes
        all_banking_hits = set()
        all_crypto_hits = set()
        for seg in segments_data:
            for hit in seg.get("banking_hits", []):
                all_banking_hits.add(hit)
            for hit in seg.get("crypto_hits", []):
                all_crypto_hits.add(hit)
                
        metadata_dict["aggregated_banking_hits"] = list(all_banking_hits)
        metadata_dict["aggregated_crypto_hits"] = list(all_crypto_hits)

        # Clean up any previous analysis records if re-running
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
        
        # Pre-generate DOCX, PDF, and HTML evidence reports by default
        try:
            generate_docx_report(str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id, complaint_date=getattr(task, "complaint_date", None))
            generate_evidence_report(output_dir=str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id)
            generate_html_report(str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id)
        except Exception as report_err:
            logger.warning(f"Could not auto-generate reports in background: {report_err}")

        db.commit()
    except Exception as e:
        task.status = "error"
        task.error_message = str(e)
        db.commit()
    finally:
        db.close()


@app.post("/test-vision")
async def test_vision(image_file: UploadFile = File(...)):
    """Quickly tests the LM Studio local vision LLM with a single uploaded image."""
    from engine.llm_summary import generate_segment_summary
    import cv2
    import pytesseract
    
    with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as tmp:
        shutil.copyfileobj(image_file.file, tmp)
        tmp_path = tmp.name
        
    try:
        ocr_text = ""
        try:
            img = cv2.imread(tmp_path)
            if img is not None:
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                # Quick OCR pass for testing context
                ocr_text = pytesseract.image_to_string(gray, lang="eng").replace('\n', ' ').strip()
        except Exception as e:
            print(f"OCR failed in test-vision: {e}")

        summary = generate_segment_summary(image_path=tmp_path, ocr_text=ocr_text)
        return {"filename": image_file.filename, "ai_summary": summary}
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)


@app.post("/analyze")
async def analyze_video(background_tasks: BackgroundTasks, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Uploads a video, creates a DB task, and starts background analysis."""
    # Save uploaded file to the permanent uploads directory immediately
    # We must first create the DB task to get its ID for the filename
    new_task = VideoTask(
        original_filename=file.filename,
        status="processing",
        progress=0.0
    )
    db.add(new_task)
    db.commit()
    db.refresh(new_task)
    
    file_path = f"uploads/{new_task.id}_{file.filename}"
    with open(file_path, 'wb') as f:
        f.write(await file.read())
        
    # Update the DB task with the actual saved filename
    new_task.original_filename = os.path.basename(file_path)
    db.commit()
        
    background_tasks.add_task(process_video_background, new_task.id, file_path)
    
    # Return string task_id to maintain frontend compatibility
    return {"task_id": str(new_task.id)}


class CrawlRequest(BaseModel):
    url: str
    duration: Optional[int] = 180

class SyncSheetRequest(BaseModel):
    sheet_url: Optional[str] = None

@app.post("/seeds/sync-google-sheet")
def sync_seeds_endpoint(req: SyncSheetRequest):
    """Syncs seed credentials from a Google Sheet CSV export on demand."""
    from engine.sheet_sync import sync_seed_accounts_from_sheet
    res = sync_seed_accounts_from_sheet(req.sheet_url, force=True)
    return res

@app.get("/seeds/sync-status")
def get_sheet_sync_status_endpoint():
    """Returns persistent Google Sheet sync configuration, 4-hour schedule, and sync metadata."""
    from engine.sheet_sync import load_sync_config
    return load_sync_config()


@app.get("/seeds/status")
def get_seeds_status():
    """Returns the count and domain list of currently configured seed accounts."""
    csv_path = os.path.join(os.path.dirname(__file__), "rules", "seed_accounts.csv")
    if not os.path.exists(csv_path):
        return {"exists": False, "count": 0, "domains": []}
    try:
        with open(csv_path, mode="r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            domains = []
            for row in reader:
                url_val = row.get("Url", "").strip()
                if url_val and url_val not in domains:
                    domains.append(url_val)
            return {"exists": True, "count": len(domains), "domains": domains}
    except Exception as e:
        return {"exists": False, "count": 0, "domains": [], "error": str(e)}

@app.get("/seeds")
def get_seed_accounts_endpoint():
    """Returns list of seed account configurations and credentials."""
    from pathlib import Path
    
    csv_file = Path("rules/seed_accounts.csv")
    if not csv_file.exists():
        csv_file = Path("rules/seed_accounts.csv.bak")
    
    seeds = []
    if csv_file.exists():
        try:
            with open(csv_file, "r", encoding="utf-8-sig", errors="ignore") as f:
                reader = csv.DictReader(f)
                last_name = ""
                for row in reader:
                    url = (row.get("Url") or row.get("url") or "").strip()
                    name = (row.get("Name") or row.get("name") or "").strip()
                    if name:
                        last_name = name
                    else:
                        name = last_name
                    
                    if url:
                        seeds.append({
                            "name": name or "Unknown Platform",
                            "url": url,
                            "email": (row.get("E-mail ID") or row.get("email") or "").strip(),
                            "mobile": (row.get("Mobile Number") or row.get("mobile") or "").strip(),
                            "password": (row.get("Password") or row.get("password") or "").strip(),
                            "otp": (row.get("OTP (Y/N)") or row.get("otp") or "").strip(),
                            "captcha": (row.get("Captcha (Y/N)") or row.get("captcha") or "").strip(),
                            "username": (row.get("Username") or row.get("username") or "").strip()
                        })
        except Exception as e:
            logging.error(f"Error reading seed accounts CSV: {e}")
            
    return {"total": len(seeds), "seeds": seeds}


@app.post("/crawl")
async def start_crawl_analysis(
    req: CrawlRequest, 
    background_tasks: BackgroundTasks, 
    db: Session = Depends(get_db)
):
    """
    Crawls a URL autonomously, records the screen as a video, and processes it.
    """
    raw_url = req.url.strip()
    if not raw_url.startswith(("http://", "https://")):
        raw_url = f"https://{raw_url}"
    
    parsed_url = urlparse(raw_url)
    domain = parsed_url.netloc.replace("www.", "") or "unknown_domain"
    clean_domain = "".join(c for c in domain if c.isalnum() or c in ".-_")
    
    # 1. Create DB Task immediately
    new_task = VideoTask(
        original_filename=f"{clean_domain}.webm",
        status="processing",
        progress=0.0
    )
    db.add(new_task)
    db.commit()
    db.refresh(new_task)
    
    # Initialize crawler state
    CRAWLER_STATES[new_task.id] = {
        "status": "running",
        "otp_code": None,
        "event": asyncio.Event()
    }

    # 2. Define background sequence
    async def run_crawl_sequence(task_id: int, url: str, duration: int, clean_domain: str):
        current_task_id_var.set(task_id)
        logger.info(f"Task #{task_id}: Launching stealth crawl session for {url} ({duration}s duration)")
        async def request_otp_from_user():
            if task_id in CRAWLER_STATES:
                CRAWLER_STATES[task_id]["crawler_state"] = "waiting_for_otp"
                await CRAWLER_STATES[task_id]["event"].wait()
                otp = CRAWLER_STATES[task_id]["otp_code"]
                CRAWLER_STATES[task_id]["event"].clear()
                CRAWLER_STATES[task_id]["crawler_state"] = "active"
                return otp
            return None

        def state_callback(key, value):
            if task_id in CRAWLER_STATES:
                CRAWLER_STATES[task_id][key] = value

        try:
            # Pass task_id so crawler can update state if needed
            video_path = await crawl_and_record(url, duration=duration, task_id=task_id, otp_callback=request_otp_from_user, state_callback=state_callback)
            start_similarity_check(task_id)
            
            dest_path = f"uploads/{task_id}_{clean_domain}.webm"
            shutil.move(video_path, dest_path)
            
            # Update DB with final filename
            db_session = SessionLocal()
            task = db_session.query(VideoTask).filter(VideoTask.id == task_id).first()
            if task:
                task.original_filename = os.path.basename(dest_path)
                db_session.commit()
            db_session.close()

            # Clean up crawler state
            CRAWLER_STATES.pop(task_id, None)

            # 3. Start Video Processing Background Task
            process_video_background(task_id, dest_path)
            
        except Exception as e:
            db_session = SessionLocal()
            task = db_session.query(VideoTask).filter(VideoTask.id == task_id).first()
            if task:
                task.status = "error"
                task.error_message = f"Crawler failed: {str(e)}"
                db_session.commit()
            db_session.close()
            CRAWLER_STATES.pop(task_id, None)

    # Launch sequence with requested duration (default 180s for full payment execution)
    crawl_dur = req.duration if req.duration and req.duration >= 30 else 180
    background_tasks.add_task(run_crawl_sequence, new_task.id, raw_url, crawl_dur, clean_domain)

    return {"task_id": str(new_task.id), "message": f"Crawling started in background ({crawl_dur}s recording)"}


class TargetItem(BaseModel):
    url: Optional[str] = None
    channel: Optional[str] = None
    target_id: Optional[str] = None

    @property
    def resolved_url(self) -> str:
        return (self.channel or self.url or "").strip()


class InvestigateRequest(BaseModel):
    complaint_number: Optional[str] = None
    complaint_id: Optional[str] = None
    job_id: Optional[str] = None
    complaint_date: Optional[str] = None
    assigned_date: Optional[str] = None
    
    # Single target support
    channel: Optional[str] = None
    url: Optional[str] = None
    target_id: Optional[str] = None
    
    # Multi-target / list support
    targets: Optional[List[TargetItem]] = None
    urls: Optional[List[str]] = None
    
    duration: Optional[int] = 60
    callback_url: Optional[str] = None


async def run_sequential_investigations(
    complaint_number: str,
    target_items: list[dict],
    job_id: Optional[str] = None,
    duration: int = 60,
    callback_url: Optional[str] = None,
    complaint_date: Optional[str] = None
):
    """
    Executes investigations sequentially (one-by-one).
    Dispatches an individual multipart/form-data callback to OG-PRATS
    per target immediately as each completes or fails.
    """
    total = len(target_items)
    logger.info(f"Starting sequential investigation of {total} target(s) for Complaint #{complaint_number} (Job: {job_id})")

    for idx, item in enumerate(target_items, start=1):
        target_url = item.get("url")
        target_id = item.get("target_id")
        
        if not target_url:
            continue
            
        logger.info(f"[{idx}/{total}] Processing target: {target_url} (Target ID: {target_id})")
        
        norm_url = target_url if target_url.startswith(("http://", "https://")) else f"https://{target_url}"
        parsed_url = urlparse(norm_url)
        domain = parsed_url.netloc.replace("www.", "") or "unknown_domain"
        clean_domain = "".join(c for c in domain if c.isalnum() or c in ".-_")
        
        db_session = SessionLocal()
        new_task = VideoTask(
            original_filename=f"{clean_domain}.webm",
            status="processing",
            progress=0.0,
            complaint_id=complaint_number,
            job_id=job_id,
            target_id=target_id,
            complaint_date=complaint_date
        )
        db_session.add(new_task)
        db_session.commit()
        db_session.refresh(new_task)
        task_id = new_task.id
        db_session.close()
        current_task_id_var.set(task_id)
        
        CRAWLER_STATES[task_id] = {
            "status": "running",
            "otp_code": None,
            "event": asyncio.Event()
        }
        
        async def request_otp_from_user():
            if task_id in CRAWLER_STATES:
                CRAWLER_STATES[task_id]["crawler_state"] = "waiting_for_otp"
                try:
                    await asyncio.wait_for(CRAWLER_STATES[task_id]["event"].wait(), timeout=45.0)
                    otp = CRAWLER_STATES[task_id]["otp_code"]
                    CRAWLER_STATES[task_id]["event"].clear()
                    CRAWLER_STATES[task_id]["crawler_state"] = "active"
                    return otp
                except asyncio.TimeoutError:
                    logger.warning(f"OTP wait timed out (45s) for Task #{task_id}. Continuing exploration without OTP.")
                    CRAWLER_STATES[task_id]["crawler_state"] = "active"
                    return None
            return None

        def state_callback(key, value):
            if task_id in CRAWLER_STATES:
                CRAWLER_STATES[task_id][key] = value

        dest_path = None
        try:
            # 1. Automated Stealth Crawling & Screen Recording
            video_path = await crawl_and_record(
                target_url, 
                duration=duration, 
                task_id=task_id, 
                otp_callback=request_otp_from_user, 
                state_callback=state_callback
            )
            start_similarity_check(task_id)
            dest_path = f"uploads/{task_id}_{clean_domain}.webm"
            shutil.move(video_path, dest_path)
            
            db_session = SessionLocal()
            task = db_session.query(VideoTask).filter(VideoTask.id == task_id).first()
            if task:
                task.original_filename = os.path.basename(dest_path)
                db_session.commit()
            db_session.close()
            CRAWLER_STATES.pop(task_id, None)
            
            # 2. Sequential Computer Vision & OCR Processing
            await asyncio.to_thread(process_video_background, task_id, dest_path)
            
            # 3. Locate Generated Forensic Report (DOCX by default per OG-PRATS spec, fall back to PDF)
            output_dir = Path(f"outputs/{task_id}")
            report_docx = output_dir / "evidence_report.docx"
            report_pdf = output_dir / "evidence_report.pdf"
            
            # Ensure DOCX report is generated
            if not report_docx.exists():
                try:
                    generate_docx_report(str(output_dir), task_id=str(task_id), complaint_id=complaint_number, complaint_date=complaint_date)
                except Exception as docx_err:
                    logger.warning(f"Could not generate docx report: {docx_err}")

            chosen_report = None
            if report_docx.exists():
                chosen_report = str(report_docx)
            elif report_pdf.exists():
                chosen_report = str(report_pdf)
                
            # 4. Dispatch Individual Callback to OG-PRATS
            send_web_investigator_callback(
                complaint_number=complaint_number,
                channel=target_url,
                status="completed",
                report_file_path=chosen_report,
                job_id=job_id,
                target_id=target_id,
                callback_url=callback_url
            )
            logger.info(f"[{idx}/{total}] Completed target: {target_url}")
            
        except Exception as e:
            logger.error(f"[{idx}/{total}] Failed target {target_url}: {e}")
            db_session = SessionLocal()
            task = db_session.query(VideoTask).filter(VideoTask.id == task_id).first()
            if task:
                task.status = "error"
                task.error_message = f"Investigation failed: {str(e)}"
                db_session.commit()
            db_session.close()
            CRAWLER_STATES.pop(task_id, None)
            
            # Dispatch Failure Callback to OG-PRATS
            send_web_investigator_callback(
                complaint_number=complaint_number,
                channel=target_url,
                status="failed",
                error=str(e),
                job_id=job_id,
                target_id=target_id,
                callback_url=callback_url
            )


@app.post("/api/v1/investigate")
@app.post("/v1/investigate")
async def start_investigation(
    req: InvestigateRequest,
    background_tasks: BackgroundTasks
):
    """
    Standard ingestion endpoint for OG-PRATS.
    Accepts single or multiple targets and processes them sequentially,
    dispatching an individual multipart/form-data callback per target upon completion.
    """
    complaint_num = req.complaint_number or req.complaint_id or "GENERAL"
    
    # Consolidate target items
    target_items = []
    if req.targets:
        for t in req.targets:
            u = t.resolved_url
            if u:
                target_items.append({"url": u, "target_id": t.target_id})
    elif req.urls:
        for u in req.urls:
            if u and u.strip():
                target_items.append({"url": u.strip(), "target_id": None})
    else:
        single_url = (req.channel or req.url or "").strip()
        if single_url:
            target_items.append({"url": single_url, "target_id": req.target_id})
            
    if not target_items:
        return JSONResponse(status_code=400, content={"error": "No valid targets/URLs provided in request."})
        
    duration = req.duration or 60
    complaint_date = req.complaint_date or req.assigned_date
    
    background_tasks.add_task(
        run_sequential_investigations,
        complaint_num,
        target_items,
        req.job_id,
        duration,
        req.callback_url,
        complaint_date
    )
    
    return {
        "status": "accepted",
        "complaint_number": complaint_num,
        "job_id": req.job_id,
        "total_targets": len(target_items),
        "execution_mode": "sequential",
        "message": f"Sequential investigation started for {len(target_items)} target(s). Callbacks will be dispatched individually to OG-PRATS."
    }


class BatchCrawlRequest(BaseModel):
    complaint_id: str
    urls: list[str]


@app.post("/crawl_batch")
async def start_batch_crawl(
    req: BatchCrawlRequest,
    background_tasks: BackgroundTasks
):
    """Legacy alias for backward compatibility; delegates to sequential runner."""
    target_items = [{"url": u.strip(), "target_id": None} for u in req.urls if u.strip()]
    background_tasks.add_task(
        run_sequential_investigations,
        req.complaint_id,
        target_items,
        None,
        60,
        None
    )
    return {"message": f"Sequential batch processing started for {len(target_items)} URLs under Complaint ID {req.complaint_id}"}



@app.get("/status/{task_id}")
def get_status(task_id: str, db: Session = Depends(get_db)):
    """Returns the current progress and status of a task from the database."""
    try:
        task_id_int = int(task_id)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "Invalid task ID format"})
        
    task = db.query(VideoTask).filter(VideoTask.id == task_id_int).first()
    if not task:
        return JSONResponse(status_code=404, content={"detail": "Task not found"})
        
    crawler_state = CRAWLER_STATES.get(task_id_int, {})
        
    live_progress = crawler_state.get("progress")
    if live_progress is None:
        live_progress = task.progress
        
    # Fetch recent logs specifically captured for this task; if none yet, provide latest global logs
    task_log_list = list(TASK_LOGS.get(task_id_int, []))
    if not task_log_list and task.status == "processing":
        # Fall back to latest global execution logs if task-specific buffer is sparse
        task_log_list = list(GLOBAL_LOGS)
    recent_logs = task_log_list[-35:]

    return {
        "status": task.status,
        "crawler_state": crawler_state.get("crawler_state") or crawler_state.get("status"),
        "current_phase": crawler_state.get("current_phase", "init"),
        "progress": live_progress,
        "original_filename": task.original_filename,
        "error_message": task.error_message,
        "processing_time_seconds": task.processing_time_seconds,
        "recent_logs": recent_logs
    }

@app.get("/tasks/{task_id}/logs")
def get_task_logs(task_id: str):
    """Returns the full in-memory execution logs buffered for this task."""
    try:
        task_id_int = int(task_id)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "Invalid task ID format"})
    logs = list(TASK_LOGS.get(task_id_int, []))
    if not logs:
        logs = list(GLOBAL_LOGS)
    return {"task_id": task_id_int, "logs": logs}


@app.get("/tasks/{task_id}/similarity")
@app.get("/api/tasks/{task_id}/similarity")
def get_task_similarity(task_id: int):
    """This crawl's website, the similar websites (owner + software scores, evidence) and its parameters.
    status: no_capture / crawling / pending / empty / ready (see similarity_check.pipeline.task_report)."""
    try:
        from similarity_check.pipeline import task_report
        return task_report(task_id)
    except Exception as e:
        logger.warning(f"Similarity report for task {task_id} unavailable: {e}")
        return JSONResponse(status_code=503, content={"status": "unavailable", "detail": str(e)})


class OTPRequest(BaseModel):
    otp: str

@app.post("/submit_otp/{task_id}")
def submit_otp(task_id: int, req: OTPRequest):
    if task_id in CRAWLER_STATES:
        CRAWLER_STATES[task_id]["otp_code"] = req.otp
        CRAWLER_STATES[task_id]["status"] = "running"
        CRAWLER_STATES[task_id]["event"].set()
        return {"success": True}
    return JSONResponse(status_code=404, content={"detail": "Crawler not waiting for OTP or not found"})


@app.get("/tasks/active")
@app.get("/api/tasks/active")
def get_active_tasks(db: Session = Depends(get_db)):
    """Returns all currently pending, processing, or waiting-for-otp tasks."""
    active_tasks = db.query(VideoTask).filter(
        VideoTask.status.in_(["processing", "pending", "waiting_for_otp", "running"])
    ).order_by(VideoTask.id.desc()).all()
    
    result = []
    for t in active_tasks:
        c_state = CRAWLER_STATES.get(t.id, {})
        result.append({
            "id": t.id,
            "original_filename": t.original_filename,
            "status": t.status,
            "progress": c_state.get("progress", t.progress),
            "crawler_state": c_state.get("crawler_state") or c_state.get("status"),
            "current_phase": c_state.get("current_phase", "running"),
            "created_at": t.created_at.isoformat() if t.created_at else None
        })
    return result


@app.post("/tasks/{task_id}/cancel")
@app.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: int, db: Session = Depends(get_db)):
    """Cancels an ongoing processing task and releases crawler state."""
    task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
    if not task:
        return JSONResponse(status_code=404, content={"detail": f"Task #{task_id} not found."})
    
    if task_id in CRAWLER_STATES:
        CRAWLER_STATES[task_id]["status"] = "cancelled"
        if "event" in CRAWLER_STATES[task_id]:
            CRAWLER_STATES[task_id]["event"].set()
        CRAWLER_STATES.pop(task_id, None)
        
    task.status = "error"
    task.error_message = "Task cancelled by user / team administrator."
    db.commit()
    return {"success": True, "message": f"Task #{task_id} has been cancelled."}


@app.post("/system/clean-stale")
@app.post("/api/system/clean-stale")
def clean_stale_tasks_endpoint(db: Session = Depends(get_db)):
    """Cleans up any hung tasks from interrupted sessions."""
    stale = db.query(VideoTask).filter(VideoTask.status.in_(["processing", "pending", "waiting_for_otp"])).all()
    cleaned = 0
    for t in stale:
        if t.id not in CRAWLER_STATES:
            t.status = "error"
            t.error_message = "Cleaned up: Task was interrupted or worker died."
            cleaned += 1
    db.commit()
    return {"cleaned_tasks": cleaned}


@app.get("/analyses")
def list_analyses(db: Session = Depends(get_db)):
    """Lists all completed analyses from the database."""
    completed_tasks = db.query(VideoTask).filter(VideoTask.status == "complete").all()
    # Return list of dicts to support grouping by complaint_id in UI
    return [
        {
            "id": str(task.id),
            "video_name": task.original_filename,
            "complaint_id": task.complaint_id
        } 
        for task in completed_tasks
    ]


@app.get("/analyses_detailed")
def list_analyses_detailed(db: Session = Depends(get_db)):
    """Lists all analyses with detailed status for the React sidebar."""
    tasks = db.query(VideoTask).order_by(VideoTask.id.desc()).all()
    return [
        {
            "id": str(task.id),
            "video_name": task.original_filename or f"Task {task.id}",
            "status": task.status,
            "progress": task.progress or 0.0,
            "complaint_id": task.complaint_id,
            "complaint_date": getattr(task, "complaint_date", None),
            "job_id": getattr(task, "job_id", None),
            "target_id": getattr(task, "target_id", None),
            "created_at": task.created_at.isoformat() if task.created_at else None,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            "processing_time_seconds": task.processing_time_seconds,
            "error_message": task.error_message
        }
        for task in tasks
    ]


@app.get("/api/v1/ingestion/callbacks")
@app.get("/v1/ingestion/callbacks")
def list_callback_history(limit: int = 50):
    """Returns recent callbacks dispatched to OG-PRATS."""
    return get_callback_history(limit=limit)


@app.post("/api/v1/ingestion/callbacks/retry/{task_id}")
@app.post("/v1/ingestion/callbacks/retry/{task_id}")
def retry_callback_for_task(task_id: int, db: Session = Depends(get_db)):
    """Manually re-dispatches evidence callback for a completed investigation task."""
    task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
    if not task:
        return JSONResponse(status_code=404, content={"detail": f"Task #{task_id} not found."})
        
    output_dir = Path(f"outputs/{task_id}")
    report_docx = output_dir / "evidence_report.docx"
    report_pdf = output_dir / "evidence_report.pdf"
    
    if not report_docx.exists():
        try:
            generate_docx_report(str(output_dir), task_id=str(task_id), complaint_id=task.complaint_id or "", complaint_date=getattr(task, "complaint_date", None))
        except Exception as e:
            logger.warning(f"Could not generate docx report during retry: {e}")
            
    chosen_report = None
    if report_docx.exists():
        chosen_report = str(report_docx)
    elif report_pdf.exists():
        chosen_report = str(report_pdf)
        
    channel = "unknown_target"
    for cb in get_callback_history():
        if cb.get("job_id") == task.job_id or str(cb.get("complaint_number")) == str(task.complaint_id):
            if cb.get("channel"):
                channel = cb.get("channel")
                break
    if channel == "unknown_target":
        summary = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == task_id).first()
        if summary and summary.metadata_json and (summary.metadata_json.get("target_url") or summary.metadata_json.get("url")):
            channel = summary.metadata_json.get("target_url") or summary.metadata_json.get("url")
        else:
            fn = task.original_filename.replace(".webm", "").replace(".mp4", "")
            if fn.startswith(f"{task_id}_"):
                fn = fn[len(f"{task_id}_"):]
            channel = fn

    result = send_web_investigator_callback(
        complaint_number=task.complaint_id or "GENERAL",
        channel=channel,
        status="completed" if task.status in ["complete", "completed"] else "failed",
        report_file_path=chosen_report,
        job_id=task.job_id,
        target_id=task.target_id,
        error=task.error_message if task.status not in ["complete", "completed"] else None
    )
    return result


def resolve_task_report_id(task, output_dir: Path) -> str:
    """
    Constructs standardized Report ID according to OG-PRATS specification:
    Web-complaint_id-YYYY-assigned_date(DDMMYYYY)-domain-completion_date(DDMonthNameYYYY)
    Example: Web-335-2026-05102026-winadda-5October2026
    """
    target_domain = None
    crawler_meta_path = output_dir / "crawler_forensics.json"
    if crawler_meta_path.exists():
        try:
            with open(crawler_meta_path, "r", encoding="utf-8") as f:
                cf = json.load(f)
                target_domain = cf.get("domain") or (urlparse(cf.get("url", "")).netloc if cf.get("url") else None)
        except Exception:
            pass

    if not target_domain and task and task.original_filename:
        fname = str(task.original_filename)
        clean_fn = re.sub(r"^\d+_", "", fname)
        clean_fn = re.sub(r"\.[a-zA-Z0-9]+$", "", clean_fn)
        target_domain = clean_fn

    complaint_id = task.complaint_id if task else None
    complaint_date = getattr(task, "complaint_date", None) if task else None
    comp_time = getattr(task, "completed_at", None) or getattr(task, "created_at", None) or datetime.now()

    return build_report_id(
        task_id=task.id if task else None,
        complaint_id=complaint_id,
        complaint_date=complaint_date,
        target_domain=target_domain,
        completion_datetime=comp_time
    )


@app.get("/analyses/{task_id}/summary")
def get_analysis_summary(task_id: str, db: Session = Depends(get_db)):
    """Fetches the JSON and text summaries for a specific analysis from PostgreSQL."""
    try:
        task_id_int = int(task_id)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "Invalid task ID format"})
        
    task = db.query(VideoTask).filter(VideoTask.id == task_id_int).first()
    if not task or task.status not in ["complete", "completed"]:
        return JSONResponse(status_code=404, content={"detail": "Analysis not found or not completed"})
        
    summary = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == task_id_int).first()
    segments = db.query(VideoSegment).filter(VideoSegment.task_id == task_id_int).order_by(VideoSegment.segment_index).all()
    
    # Reconstruct the expected JSON shape for the Streamlit dashboard
    segment_verdicts = []
    for s in segments:
        segment_verdicts.append({
            "segment_index": s.segment_index,
            "start_time": s.start_time,
            "end_time": s.end_time,
            "qr_detected": s.qr_detected,
            "banking_context": s.banking_context,
            "crypto_context": s.crypto_context,
            "transaction_likely": s.transaction_likely,
            "proof_frame": s.proof_frame_path,
            "ai_summary": s.ai_summary or ""
        })
        
    meta_dict = summary.metadata_json if summary and summary.metadata_json else {}
    output_dir = Path(f"outputs/{task_id}")
    report_id = resolve_task_report_id(task, output_dir)
        
    return {
        "original_filename": task.original_filename,
        "report_id": report_id,
        "segment_verdicts": segment_verdicts,
        "final_summary": meta_dict.get("final_summary"),
        "betting_segment_scores": summary.betting_segment_scores if summary else None,
        "betting_transaction_attribution": meta_dict.get("betting_transaction_attribution"),
        "crypto_betting_attribution": summary.crypto_betting_attribution if summary else None,
        "final_summary_txt": meta_dict.get("final_summary_txt", ""),
        "final_verdict_report_txt": summary.final_verdict_report_txt if summary else "",
        "metadata": meta_dict
    }


@app.get("/analyses/{task_id}/export/{export_format}")
def export_analysis_report(
    task_id: str, 
    export_format: str, 
    regenerate: bool = False, 
    db: Session = Depends(get_db)
):
    """Exports evidence report in PDF, HTML, DOCX, or JSON format. Uses standardized Report ID for filename."""
    try:
        task_id_int = int(task_id)
    except ValueError:
        return JSONResponse(status_code=400, content={"detail": "Invalid task ID format"})

    task = db.query(VideoTask).filter(VideoTask.id == task_id_int).first()
    if not task:
        return JSONResponse(status_code=404, content={"detail": "Analysis task not found"})

    output_dir = Path(f"outputs/{task_id}")
    if not output_dir.exists():
        return JSONResponse(status_code=404, content={"detail": f"Output directory outputs/{task_id} not found"})

    fmt = export_format.lower()
    complaint_id = task.complaint_id or "N/A"
    report_id = resolve_task_report_id(task, output_dir)
    file_stem = report_id or f"evidence_report_task_{task_id}"

    if fmt == "pdf":
        target_file = output_dir / "evidence_report.pdf"
        if not regenerate and target_file.exists() and target_file.stat().st_size > 1000:
            return FileResponse(str(target_file), media_type="application/pdf", filename=f"{file_stem}.pdf")
        pdf_path = generate_evidence_report(output_dir=str(output_dir), task_id=str(task_id), complaint_id=complaint_id)
        return FileResponse(pdf_path, media_type="application/pdf", filename=f"{file_stem}.pdf")

    elif fmt == "html":
        target_file = output_dir / "evidence_report.html"
        if not regenerate and target_file.exists() and target_file.stat().st_size > 1000:
            return FileResponse(str(target_file), media_type="text/html", filename=f"{file_stem}.html")
        html_path = generate_html_report(str(output_dir), task_id=str(task_id), complaint_id=complaint_id)
        return FileResponse(html_path, media_type="text/html", filename=f"{file_stem}.html")

    elif fmt in ["docx", "doc"]:
        target_file = output_dir / "evidence_report.docx"
        if not regenerate and target_file.exists() and target_file.stat().st_size > 1000:
            return FileResponse(str(target_file), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", filename=f"{file_stem}.docx")
        docx_path = generate_docx_report(str(output_dir), task_id=str(task_id), complaint_id=complaint_id, complaint_date=getattr(task, "complaint_date", None))
        return FileResponse(docx_path, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document", filename=f"{file_stem}.docx")

    elif fmt == "json":
        target_file = output_dir / "evidence_report.json"
        if not regenerate and target_file.exists() and target_file.stat().st_size > 50:
            return FileResponse(str(target_file), media_type="application/json", filename=f"{file_stem}.json")
        summary_data = get_analysis_summary(task_id, db)
        json_path = output_dir / "evidence_report.json"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(summary_data, f, indent=2)
        return FileResponse(json_path, media_type="application/json", filename=f"{file_stem}.json")

    else:
        return JSONResponse(status_code=400, content={"detail": "Unsupported export format. Supported formats: pdf, html, docx, json"})


@app.get("/analyses/{task_id}/report")
def get_analysis_report_alias(task_id: str, format: str = "html", db: Session = Depends(get_db)):
    """Convenience endpoint alias for downloading reports by format query parameter."""
    return export_analysis_report(task_id=task_id, export_format=format, db=db)


# =========================================================================
# 🧪 Automated Forensic Benchmark & Quality Test Suite Endpoints
# =========================================================================
from crawler_engine.benchmark_manager import benchmark_manager

class BenchmarkStartRequest(BaseModel):
    mode: str = "fast_auth"
    limit: Optional[int] = None
    site: Optional[str] = None
    concurrency: int = 3

@app.post("/benchmark/start")
@app.post("/api/benchmark/start")
async def start_seed_benchmark(req: BenchmarkStartRequest):
    """Starts concurrent automated benchmark across seeded accounts."""
    res = await benchmark_manager.start_benchmark(
        mode=req.mode,
        limit=req.limit,
        site_filter=req.site,
        concurrency=req.concurrency
    )
    return res

@app.get("/benchmark/status")
@app.get("/api/benchmark/status")
def get_seed_benchmark_status():
    """Returns real-time progress, live ETA, active browser targets, and KPI metrics."""
    return benchmark_manager.get_status()

@app.post("/benchmark/stop")
@app.post("/api/benchmark/stop")
async def stop_seed_benchmark():
    """Stops the active benchmark run."""
    return await benchmark_manager.stop_benchmark()

@app.get("/benchmark/report/html")
@app.get("/api/benchmark/report/html")
def get_seed_benchmark_html():
    """Serves the latest interactive HTML benchmark scorecard."""
    report_path = Path("outputs/benchmark_results/benchmark_report_latest.html")
    json_path = Path("outputs/benchmark_results/benchmark_report_latest.json")
    
    results = benchmark_manager.job_state.get("results")
    if (not results or len(results) == 0) and json_path.exists():
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                results = data.get("results", data) if isinstance(data, dict) else data
        except Exception:
            pass

    if results and len(results) > 0:
        benchmark_manager.render_html_report(results, str(report_path))

    if not report_path.exists():
        return JSONResponse(status_code=404, content={"detail": "Benchmark report not found. Run a benchmark first."})
    return FileResponse(str(report_path), media_type="text/html")



