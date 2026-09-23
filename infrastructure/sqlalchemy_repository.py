"""
Infrastructure Adapter - SQLAlchemy Persistence Repository.
Implements ITaskRepository protocol.
"""
from typing import Optional
from domain.interfaces import ITaskRepository
from domain.entities import VideoTaskEntity, EvidenceVerdictEntity
from database import SessionLocal
from models import VideoTask, AnalysisSummary

class SQLAlchemyTaskRepository(ITaskRepository):
    def create_task(self, target_url: str, domain: str) -> VideoTaskEntity:
        db = SessionLocal()
        try:
            task = VideoTask(
                original_filename=f"{domain}.webm",
                status="processing",
                progress=0.0
            )
            db.add(task)
            db.commit()
            db.refresh(task)
            return VideoTaskEntity(
                id=task.id,
                target_url=target_url,
                domain=domain,
                status=task.status,
                progress=task.progress,
                created_at=task.created_at
            )
        finally:
            db.close()

    def get_task(self, task_id: int) -> Optional[VideoTaskEntity]:
        db = SessionLocal()
        try:
            task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
            if not task:
                return None
            return VideoTaskEntity(
                id=task.id,
                target_url=task.original_filename or "",
                domain="",
                status=task.status or "unknown",
                progress=task.progress or 0.0,
                error_message=task.error_message
            )
        finally:
            db.close()

    def update_task_status(self, task_id: int, status: str, progress: float, error_message: Optional[str] = None) -> None:
        db = SessionLocal()
        try:
            task = db.query(VideoTask).filter(VideoTask.id == task_id).first()
            if task:
                task.status = status
                task.progress = progress
                if error_message:
                    task.error_message = error_message
                db.commit()
        finally:
            db.close()

    def save_verdict(self, verdict: EvidenceVerdictEntity) -> None:
        db = SessionLocal()
        try:
            v_model = db.query(AnalysisSummary).filter(AnalysisSummary.task_id == verdict.task_id).first()
            if not v_model:
                v_model = AnalysisSummary(task_id=verdict.task_id)
                db.add(v_model)
            
            v_model.overall_verdict = verdict.primary_category
            v_model.confidence_score = verdict.confidence_score
            db.commit()
        finally:
            db.close()
