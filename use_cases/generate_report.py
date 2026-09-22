"""
Application Layer Use Case - Generate Evidence Report.
Orchestrates creating standalone evidence reports for an audited task.
"""
import logging
from typing import Dict
from domain.interfaces import IReportGenerator, ITaskRepository

logger = logging.getLogger("GenerateReportUseCase")

class GenerateReportUseCase:
    def __init__(self, report_generator: IReportGenerator, task_repo: ITaskRepository):
        self.report_generator = report_generator
        self.task_repo = task_repo

    def execute(self, task_id: int) -> Dict[str, str]:
        """
        Generates .docx, .pdf, and .html evidence reports for a task.
        """
        logger.info(f"Executing GenerateReportUseCase for Task #{task_id}")
        output_dir = f"outputs/{task_id}"
        reports = self.report_generator.generate_evidence_package(task_id, output_dir)
        return reports
