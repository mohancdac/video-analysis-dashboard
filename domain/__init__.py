"""
Domain Layer Package Init.
"""
from domain.entities import (
    VideoTaskEntity,
    ProofFrameEntity,
    LegalIntelligenceEntity,
    APKEvidenceEntity,
    EvidenceVerdictEntity
)
from domain.interfaces import (
    ICrawlerService,
    IVisionEngine,
    ILLMService,
    IReportGenerator,
    ITaskRepository
)

__all__ = [
    "VideoTaskEntity",
    "ProofFrameEntity",
    "LegalIntelligenceEntity",
    "APKEvidenceEntity",
    "EvidenceVerdictEntity",
    "ICrawlerService",
    "IVisionEngine",
    "ILLMService",
    "IReportGenerator",
    "ITaskRepository"
]
