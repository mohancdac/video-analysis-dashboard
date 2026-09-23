"""
Domain Entities Layer - Pure Python dataclasses representing core business concepts.
Free of external dependencies (No FastAPI, SQLAlchemy, or Playwright).
"""
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from datetime import datetime

@dataclass
class APKEvidenceEntity:
    url: str
    source: str
    discovered: bool = True
    filename: Optional[str] = None
    local_path: Optional[str] = None
    sha256: Optional[str] = None
    md5: Optional[str] = None
    size_mb: Optional[float] = None
    timestamp: Optional[str] = None

@dataclass
class LegalIntelligenceEntity:
    company_name: Optional[str] = None
    registration_number: Optional[str] = None
    registered_address: Optional[str] = None
    license_number: Optional[str] = None
    jurisdiction: Optional[str] = None
    official_emails: List[str] = field(default_factory=list)
    official_telegrams: List[str] = field(default_factory=list)
    official_whatsapps: List[str] = field(default_factory=list)
    footer_links: List[Dict[str, str]] = field(default_factory=list)
    disclaimer_text: Optional[str] = None

@dataclass
class ProofFrameEntity:
    frame_number: int
    timestamp_sec: float
    image_path: str
    detected_categories: List[str] = field(default_factory=list)
    summary_text: Optional[str] = None
    bounding_boxes: List[Dict[str, Any]] = field(default_factory=list)

@dataclass
class EvidenceVerdictEntity:
    task_id: int
    domain: str
    primary_category: str
    confidence_score: float
    betting_score: float
    financial_score: float
    legal_score: float
    qr_code_detected: bool = False
    qr_payload: Optional[str] = None
    upi_id: Optional[str] = None

@dataclass
class VideoTaskEntity:
    id: int
    target_url: str
    domain: str
    status: str = "pending"
    progress: float = 0.0
    video_path: Optional[str] = None
    created_at: Optional[datetime] = None
    error_message: Optional[str] = None
    apks: List[APKEvidenceEntity] = field(default_factory=list)
    legal_info: Optional[LegalIntelligenceEntity] = None
    verdict: Optional[EvidenceVerdictEntity] = None
