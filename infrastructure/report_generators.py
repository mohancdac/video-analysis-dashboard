"""
Infrastructure Adapter - Multi-Format Report Generator (.docx, .pdf, .html).
Implements IReportGenerator protocol.
"""
import os
from typing import Dict
from domain.interfaces import IReportGenerator
from engine.generate_docx_report import generate_docx_report
from engine.generate_html_report import generate_html_report

class ReportGeneratorAdapter(IReportGenerator):
    def generate_evidence_package(
        self,
        task_id: int,
        output_dir: str
    ) -> Dict[str, str]:
        docx_path = f"{output_dir}/evidence_report.docx"
        html_path = f"{output_dir}/evidence_report.html"
        pdf_path = f"{output_dir}/evidence_report.pdf"

        # Generate DOCX
        try:
            generate_docx_report(output_dir, task_id=task_id)
        except Exception:
            pass

        # Generate HTML
        try:
            generate_html_report(task_id, output_path=html_path)
        except Exception:
            pass

        return {
            "docx": docx_path if os.path.exists(docx_path) else "",
            "html": html_path if os.path.exists(html_path) else "",
            "pdf": pdf_path if os.path.exists(pdf_path) else ""
        }
