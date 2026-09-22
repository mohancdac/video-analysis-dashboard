"""
Application Layer Use Case - Analyze Video Evidence.
Orchestrates frame extraction, computer vision OCR, Gemini vision summarization, and report generation.
"""
import logging
import os
from typing import Dict, Any
from domain.interfaces import IVisionEngine, ILLMService, IReportGenerator, ITaskRepository
from domain.entities import ProofFrameEntity

logger = logging.getLogger("AnalyzeVideoUseCase")

class AnalyzeVideoUseCase:
    def __init__(
        self,
        vision_engine: IVisionEngine,
        llm_service: ILLMService,
        report_generator: IReportGenerator,
        task_repo: ITaskRepository
    ):
        self.vision_engine = vision_engine
        self.llm_service = llm_service
        self.report_generator = report_generator
        self.task_repo = task_repo

    def execute(self, task_id: int, video_path: str) -> Dict[str, Any]:
        """
        Runs the complete video computer vision, OCR, LLM vision summary, and report generation pipeline.
        """
        logger.info(f"Executing AnalyzeVideoUseCase for Task #{task_id} - Video: {video_path}")
        self.task_repo.update_task_status(task_id, "processing", 50.0)

        task_output_dir = f"outputs/{task_id}"
        os.makedirs(task_output_dir, exist_ok=True)

        # 1. Computer Vision & Coordinate-Aware OCR Frame Extraction
        self.task_repo.update_task_status(task_id, "processing", 60.0)
        frames = self.vision_engine.extract_and_annotate_frames(video_path, task_output_dir)

        # 2. Multimodal LLM Vision Summarization
        self.task_repo.update_task_status(task_id, "processing", 75.0)
        summarized_frames = self.llm_service.generate_vision_summaries(frames)

        # 3. Multi-Format Evidence Report Generation (.docx, .pdf, .html)
        self.task_repo.update_task_status(task_id, "processing", 90.0)
        report_files = self.report_generator.generate_evidence_package(task_id, task_output_dir)

        self.task_repo.update_task_status(task_id, "completed", 100.0)
        logger.info(f"✔ AnalyzeVideoUseCase completed for Task #{task_id}")

        return {
            "task_id": task_id,
            "status": "completed",
            "frames_analyzed": len(summarized_frames),
            "reports": report_files
        }
