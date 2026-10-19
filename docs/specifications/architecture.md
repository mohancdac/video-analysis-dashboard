# Technical Architecture Blueprint
## Clean Architecture Design & Data Flow Specifications

---

### 1. Architectural Overview

The system is structured according to **Clean Architecture** (Uncle Bob's Layered Architecture). Code dependencies point **inward ONLY**, ensuring business logic and core domain entities remain completely independent of web frameworks, databases, and third-party APIs.

```mermaid
graph TD
    subgraph Layer 4: Presentation & Frameworks
        API["FastAPI Controllers (:8000)<br/>(api.py)"]
        UI["Streamlit Dashboard (:8501)<br/>(dashboard.py)"]
    end

    subgraph Layer 3: Infrastructure & Adapters
        CrawlerAdapter["Playwright Stealth Adapter<br/>(infrastructure/playwright_crawler.py)"]
        CVAdapter["OpenCV & PyTesseract Adapter<br/>(infrastructure/tesseract_vision.py)"]
        LLMAdapter["Gemini Vision API Adapter<br/>(infrastructure/gemini_llm.py)"]
        ReportAdapter["DOCX/PDF Report Adapter<br/>(infrastructure/report_generators.py)"]
        DBRepo["SQLAlchemy Repository<br/>(infrastructure/sqlalchemy_repository.py)"]
    end

    subgraph Layer 2: Application Use Cases
        CrawlUseCase["CrawlWebpageUseCase<br/>(use_cases/crawl_webpage.py)"]
        AnalyzeUseCase["AnalyzeVideoUseCase<br/>(use_cases/analyze_video.py)"]
        ReportUseCase["GenerateReportUseCase<br/>(use_cases/generate_report.py)"]
    end

    subgraph Layer 1: Core Domain Entities & Rules
        TaskEntity["VideoTaskEntity & ProofFrameEntity<br/>(domain/entities.py)"]
        Interfaces["Abstract Service Protocols<br/>(domain/interfaces.py)"]
    end

    %% Inward Dependencies
    API --> CrawlUseCase
    API --> AnalyzeUseCase
    UI --> API

    CrawlUseCase --> Interfaces
    AnalyzeUseCase --> Interfaces
    ReportUseCase --> Interfaces

    CrawlerAdapter -.->|Implements| Interfaces
    CVAdapter -.->|Implements| Interfaces
    LLMAdapter -.->|Implements| Interfaces
    ReportAdapter -.->|Implements| Interfaces
    DBRepo -.->|Implements| Interfaces
```

---

### 2. Layer Specifications

#### 🟢 Layer 1: Core Domain (`domain/`)
* **Entities (`domain/entities.py`)**: Pure Python dataclasses defining domain concepts (`VideoTaskEntity`, `ProofFrameEntity`, `LegalIntelligenceEntity`, `APKEvidenceEntity`, `EvidenceVerdictEntity`).
* **Interfaces (`domain/interfaces.py`)**: Abstract Python Protocols defining service contracts (`ICrawlerService`, `IVisionEngine`, `ILLMService`, `IReportGenerator`, `ITaskRepository`).

#### 🟡 Layer 2: Application Use Cases (`use_cases/`)
* **`CrawlWebpageUseCase`**: Manages the stealth crawl lifecycle, seed account authentication, and session recording.
* **`AnalyzeVideoUseCase`**: Orchestrates frame extraction, coordinate-aware OCR, bounding box annotation, Gemini vision summarization, and report generation.
* **`GenerateReportUseCase`**: Compiles publication-ready evidence reports.

#### 🔵 Layer 3: Infrastructure & Adapters (`infrastructure/`)
* **`PlaywrightCrawlerAdapter`**: Wraps multi-phase Playwright stealth crawler (`crawler.py`).
* **`TesseractVisionAdapter`**: Wraps OpenCV keyframe sampling and PyTesseract OCR (`extractframes.py`).
* **`GeminiLLMAdapter`**: Wraps Google Gemini Flash Vision API (`engine/llm_summary.py`) with 1024px payload optimization.
* **`ReportGeneratorAdapter`**: Wraps DOCX, PDF, and HTML report generation engines.
* **`SQLAlchemyTaskRepository`**: Implements task persistence over PostgreSQL / SQLite (`models.py`, `database.py`).

#### 🔴 Layer 4: Presentation Frameworks (`api.py` & `dashboard.py`)
* **`api.py`**: FastAPI REST API endpoints exposing `/crawl`, `/tasks`, `/verdicts`, and `/reports`. Configures Dependency Injection container.
* **`dashboard.py`**: Streamlit presentation dashboard featuring synchronized video playback, KPI metrics, and report downloads.

---

### 3. Data Flow

1. User submits URL via Streamlit UI or FastAPI `/crawl`.
2. `CrawlWebpageUseCase` launches `PlaywrightCrawlerAdapter` to record a `.webm` video.
3. `AnalyzeVideoUseCase` triggers `TesseractVisionAdapter` to extract frames and annotate bounding boxes.
4. `GeminiLLMAdapter` generates multimodal 2-3 sentence vision summaries.
5. `ReportGeneratorAdapter` compiles editable `.docx`, downloadable `.pdf`, and responsive `.html` evidence reports.
