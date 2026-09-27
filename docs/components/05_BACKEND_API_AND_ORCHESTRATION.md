# ⚙️ Component Guide: Backend API & Task Orchestration Engine (`api.py`)

## 📌 Component Overview
The **Backend API & Orchestration Engine** is a high-performance asynchronous **FastAPI** service running on port 8000. It manages task lifecycles, schedules headless crawling jobs, coordinates video analysis pipelines, serves real-time telemetry logs, and interfaces with external CMS platforms.

It implements **Clean Architecture** principles to decouple business logic from infrastructure drivers:
* **Domain Layer (`domain/`)**: Pure entity models and value objects.
* **Use Cases Layer (`use_cases/`)**: Business workflows (`CrawlWebpageUseCase`, `AnalyzeVideoUseCase`, `GenerateReportUseCase`).
* **Infrastructure Layer (`infrastructure/`)**: Concrete adapters for Playwright, Tesseract, Gemini, and SQLAlchemy.

---

## 📂 File Structure & Responsibilities

```text
├── api.py                  # Core FastAPI application, routers, dependency injection, and endpoints
├── database.py             # SQLAlchemy engine configuration, connection pooling & SQLite fallback
├── models.py               # ORM Database models: VideoTask, AnalysisSummary, VideoSegment
├── integration.py          # CMS evidence pusher & web investigator callback handlers
├── domain/                 # Clean architecture domain entities
├── use_cases/              # Core business workflows
└── infrastructure/         # External service adapters
```

---

## 🔄 Task Lifecycle & State Machine

```mermaid
stateDiagram-v2
    [*] --> Pending: POST /tasks/crawl or /tasks/analyze
    Pending --> Crawling: Worker picks up task
    Crawling --> Analyzing: Video recorded (.webm), frame extraction starts
    Analyzing --> Reporting: Frames classified, entities extracted
    Reporting --> Completed: DOCX & JSON generated, CMS notified
    Crawling --> Failed: Unrecoverable network or timeout error
    Analyzing --> Failed: Corrupt video or processing error
    Completed --> [*]
    Failed --> [*]
```

### State Definitions
1. **`pending`**: Task registered in database, awaiting execution.
2. **`crawling`**: Playwright browser launched, navigating target site, harvesting social/legal info, logging in, and exploring cashier.
3. **`analyzing`**: 1 fps frame sampling, dual-pass OCR, QR scanning, and betting activity classification.
4. **`reporting`**: Aggregating entities into `crawler_forensics.json` and compiling Word/PDF reports.
5. **`completed`**: All artifacts generated and ready for investigator review.
6. **`failed`**: Task encountered an exception (detailed in `error_message` and task logs).

---

## 🗄️ Database Architecture & Fallback Strategy

The database configuration in [`database.py`](file:///home/satyam/gaming-app-analysis/video-analysis-dashboard/database.py) supports two modes:
1. **Production (PostgreSQL via Docker)**: Connects to `postgresql://postgres:postgres@localhost:5432/gaming_analysis`. Started automatically with `docker compose up -d`.
2. **Local Fallback (SQLite)**: If PostgreSQL is unreachable, the engine transparently falls back to `sqlite:///./analysis.db` with zero configuration needed.

### Key ORM Models (`models.py`):
* **`VideoTask`**: Stores task metadata (`task_id`, `url`, `status`, `current_phase`, `video_path`, `output_dir`, `created_at`).
* **`AnalysisSummary`**: Stores high-level investigation verdicts (`betting_detected`, `payment_detected`, `confidence_score`, `total_vpas`, `claimed_license`).
* **`VideoSegment`**: Stores timestamped functional segments (`segment_type`, `start_time`, `end_time`, `confidence`).

---

## 📡 Live Telemetry & Log Streaming

To enable real-time debugging in the dashboard:
* A thread-safe `contextvars.ContextVar` (`current_task_id_var`) tracks the active task ID during asynchronous execution.
* A custom logging handler captures log records for the specific task and pushes them to an in-memory ring buffer.
* The frontend consumes live task progress via `GET /tasks/{task_id}/logs` or server-sent streaming.

---

## 🌐 Key Endpoints Reference

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `POST` | `/tasks/crawl` | Submits a target URL to initiate an automated crawl and forensic recording session. |
| `POST` | `/tasks/analyze` | Uploads an external video recording for frame extraction and OCR analysis. |
| `GET` | `/tasks` | Lists all investigation tasks with status, URL, and timestamps. |
| `GET` | `/tasks/{task_id}` | Retrieves full task status, metadata, and progress phase. |
| `GET` | `/tasks/{task_id}/logs` | Returns live log stream for real-time crawler inspection. |
| `GET` | `/analyses/{task_id}` | Retrieves complete forensic analysis, extracted entities, and scores. |
| `GET` | `/analyses/{task_id}/export/docx` | Generates and downloads the official court-ready Microsoft Word evidence report. |
| `GET` | `/analyses/{task_id}/export/pdf` | Generates and downloads the PDF evidence dossier. |
| `POST` | `/api/integration/push-to-cms` | Pushes verified financial entities to external intelligence database. |

---

## 🛠️ How to Extend or Modify This Component
1. **Adding an API Endpoint**: Add route handlers in `api.py` using FastAPI decorators. Keep handlers thin by delegating business logic to `use_cases/`.
2. **Database Migrations**: When updating columns in `models.py`, ensure existing SQLite and PostgreSQL tables are synchronized (use `scripts/init_db.py`).
