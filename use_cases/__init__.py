"""
Use Cases Layer Package Init.
"""
from use_cases.crawl_webpage import CrawlWebpageUseCase
from use_cases.analyze_video import AnalyzeVideoUseCase
from use_cases.generate_report import GenerateReportUseCase

__all__ = [
    "CrawlWebpageUseCase",
    "AnalyzeVideoUseCase",
    "GenerateReportUseCase"
]
