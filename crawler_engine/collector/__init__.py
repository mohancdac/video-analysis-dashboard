"""
Similarity collector - passive capture of crawl raw material for later cross-site
similarity. Only imported by runner.py when COLLECTOR_ENABLED is set.
"""
from crawler_engine.collector.collector import attach, Collector, read_blob

__all__ = ["attach", "Collector", "read_blob"]
