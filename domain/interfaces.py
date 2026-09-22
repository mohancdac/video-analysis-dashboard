"""
Domain Interfaces Layer - Abstract Protocols & Interfaces defining business boundaries.
Concrete adapters in the infrastructure layer implement these interfaces.
"""
from typing import Protocol, List, Dict, Any, Optional
from domain.entities import VideoTaskEntity, EvidenceVerdictEntity, ProofFrameEntity

class ICrawlerService(Protocol):
    async def crawl_and_record(
        self,
        url: str,
        duration: int = 180,
        output_dir: str = "uploads",
        task_id: Optional[int] = None,
        otp_callback=None,
        state_callback=None
    ) -> str:
        """Executes multi-phase stealth crawl and records video."""
        ...

class IVisionEngine(Protocol):
    def extract_and_annotate_frames(
        self,
        video_path: str,
        task_output_dir: str
    ) -> List[ProofFrameEntity]:
        """Extracts keyframes, performs OCR, and draws bounding boxes."""
        ...

class ILLMService(Protocol):
    def generate_vision_summaries(
        self,
        frames: List[ProofFrameEntity]
    ) -> List[ProofFrameEntity]:
        """Generates concise LLM vision summaries for proof frames."""
        ...

class IReportGenerator(Protocol):
    def generate_evidence_package(
        self,
        task_id: int,
        output_dir: str
    ) -> Dict[str, str]:
        """Generates publication-ready .docx, .pdf, and .html evidence reports."""
        ...

class ITaskRepository(Protocol):
    def create_task(self, target_url: str, domain: str) -> VideoTaskEntity:
        """Creates a new task entry in persistence."""
        ...

    def get_task(self, task_id: int) -> Optional[VideoTaskEntity]:
        """Retrieves a task by ID."""
        ...

    def update_task_status(self, task_id: int, status: str, progress: float, error_message: Optional[str] = None) -> None:
        """Updates task progress and status."""
        ...

    def save_verdict(self, verdict: EvidenceVerdictEntity) -> None:
        """Persists evidence verdict."""
        ...
