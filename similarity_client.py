"""
The dashboard's only way to reach the similarity check (similarity-check/service, its own process).
Every call raises on failure; callers already treat a failure as "similarity unavailable" and carry on,
so the crawl, the video pipeline, the reports and the OG-PRATS callback never depend on it.
"""
import os

import requests

SIMILARITY_URL = os.environ.get("SIMILARITY_URL", "http://127.0.0.1:8020").rstrip("/")


def crawl_finished(task_id: int):
    """Tell the similarity check this task's crawl is done (it scores it in the background)."""
    requests.post(f"{SIMILARITY_URL}/api/v1/tasks/{task_id}/crawl-finished", timeout=5).raise_for_status()


def task_report(task_id: int, max_values: int = 50) -> dict:
    r = requests.get(f"{SIMILARITY_URL}/api/v1/tasks/{task_id}/report", params={"max_values": max_values}, timeout=60)
    r.raise_for_status()
    return r.json()


def site_kinds(domain: str) -> list:
    r = requests.get(f"{SIMILARITY_URL}/api/v1/sites/{domain}/kinds", timeout=10)
    r.raise_for_status()
    return r.json()
