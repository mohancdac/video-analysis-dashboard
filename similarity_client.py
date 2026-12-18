"""
The dashboard's only way to reach the similarity check (similarity_check/, in this same process).
Every call raises on failure; callers already treat a failure as "similarity unavailable" and carry on,
so the crawl, the video pipeline, the reports and the OG-PRATS callback never depend on it.
"""


def crawl_finished(task_id: int):
    """This task's crawl is done: score it. api.py already calls this in a background thread."""
    from similarity_check import pipeline
    pipeline.on_crawl_finished(task_id)


def task_report(task_id: int, max_values: int = 50) -> dict:
    from similarity_check import pipeline
    return pipeline.task_report(task_id, max_values)


def site_kinds(domain: str) -> list:
    """Which kinds of parameters (wallet, upi, cashier_host, ...) were found for this website."""
    from similarity_check.models import SessionLocal, Site, SiteValue, Value
    s = SessionLocal()
    try:
        site = s.query(Site).filter(Site.domain == domain).first()
        if not site:
            return []
        rows = s.query(Value.kind).join(SiteValue, SiteValue.value_id == Value.id) \
            .filter(SiteValue.site_id == site.id).distinct()
        return sorted(k for (k,) in rows)
    finally:
        s.close()
