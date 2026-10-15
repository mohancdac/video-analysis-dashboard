#!/usr/bin/env python3
"""
Backfill historical crawl intelligence from outputs/ and video_tasks into the similarity database.

Why this script exists:
-----------------------
The similarity check system (similarity_check/) relies on the PostgreSQL 'similarity' database
(features and public schemas). Tasks executed before collector integration (Tasks 1-414) do not
have live browser crawl captures in the collector tables.

Instead of re-running Playwright browser crawls on 120+ gambling websites (which would take
hours and risk anti-bot bans), this utility extracts forensic intelligence directly from:
  1. outputs/{task_id}/crawler_forensics.json (Telegrams, WhatsApps, payment APIs, cashiers, APKs)
  2. outputs/{task_id}/frames/frame*.jpg (64-bit dHash perceptual screenshot hash)
  3. video_tasks table in video_analysis_db (domains, URLs, timestamps)

It populates:
  - public.crawl_capture (synthetic task-linked capture record)
  - features.site (unique registrable gambling platform identities)
  - features.value & features.site_value (cross-platform graph parameters)
  - features.site_capture (links task capture to site)
  - features.site_link (scored pairs with operator and template similarity + evidence)

Usage:
  ./venv/bin/python scripts/backfill_similarity_from_past_tasks.py [--dry-run] [--rescore-only]
"""

import argparse
import glob
import json
import logging
import os
import re
import sys
import uuid
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

# Add project root to sys.path
REPO_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_DIR not in sys.path:
    sys.path.insert(0, REPO_DIR)

from crawler_engine.collector.models import CrawlCapture
from similarity_check.extract import (
    TELEGRAM_NOT_ACCOUNTS,
    VENDOR_DOMAINS,
    _api_path,
    dhash,
    reg_domain,
)
from similarity_check.models import (
    SessionLocal as SimSessionLocal,
    Site,
    SiteCapture,
    SiteLink,
    ensure_tables,
    utcnow,
)
from similarity_check.pipeline import _site_for, _store_values, rescore

logger = logging.getLogger("backfill_similarity")
logger.setLevel(logging.INFO)
if not logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
    logger.addHandler(_handler)


def get_video_tasks_metadata(video_db_url: str) -> dict:
    """Fetch task metadata from video_analysis_db (id, filename, target_url, timestamps)."""
    engine = create_engine(video_db_url)
    tasks = {}
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT id, original_filename, target_url, status, created_at, completed_at FROM video_tasks ORDER BY id ASC")
        ).fetchall()
        for r in rows:
            tid, fn, turl, st, c_at, comp_at = r
            tasks[tid] = {
                "id": tid,
                "original_filename": fn,
                "target_url": turl,
                "status": st,
                "created_at": c_at,
                "completed_at": comp_at,
            }
    return tasks


def extract_task_features(task_id: int, task_meta: dict, outputs_dir: str) -> dict:
    """Extract domain, title, and all similarity parameters from a task's disk outputs."""
    td = os.path.join(outputs_dir, str(task_id))
    domain = None
    title = None
    first_url = None
    values = {}

    cf_path = os.path.join(td, "crawler_forensics.json")
    if os.path.exists(cf_path):
        try:
            with open(cf_path, "r", encoding="utf-8", errors="ignore") as f:
                cf = json.load(f)

            raw_dom = cf.get("domain") or cf.get("url") or ""
            if "://" in raw_dom:
                first_url = raw_dom
                raw_dom = urlparse(raw_dom).hostname or ""
            domain = reg_domain(raw_dom)
            title = cf.get("page_title") or cf.get("title")

            # Social intelligence (Telegrams, WhatsApps, emails)
            soc = cf.get("social_intelligence") or {}
            for t in soc.get("telegrams") or []:
                clean_t = t.strip("@").split("/")[-1].lower()
                if len(clean_t) >= 3 and clean_t not in TELEGRAM_NOT_ACCOUNTS:
                    values[("telegram", clean_t)] = {"crawler_forensics"}
            for w in soc.get("whatsapps") or []:
                clean_w = re.sub(r"\D", "", w)
                if len(clean_w) >= 8:
                    values[("whatsapp", clean_w)] = {"crawler_forensics"}
            for e in soc.get("emails") or []:
                if "@" in e and "." in e:
                    values[("email", e.lower().strip())] = {"crawler_forensics"}

            # Legal intelligence (Official Telegrams, support emails)
            leg = cf.get("legal_intelligence") or {}
            for t in leg.get("official_telegrams") or []:
                clean_t = t.strip("@").split("/")[-1].lower()
                if len(clean_t) >= 3 and clean_t not in TELEGRAM_NOT_ACCOUNTS:
                    values[("telegram", clean_t)] = {"crawler_forensics"}
            for e in leg.get("official_support_emails") or []:
                if "@" in e and "." in e:
                    values[("email", e.lower().strip())] = {"crawler_forensics"}

            # Payment / Cashier endpoints
            brand = domain.split(".")[0] if domain else ""
            for ep in cf.get("network_endpoints") or []:
                if isinstance(ep, dict):
                    aggr = ep.get("aggregator_host")
                    if aggr:
                        aggr_rd = reg_domain(aggr)
                        if aggr_rd and aggr_rd != domain and aggr_rd not in VENDOR_DOMAINS:
                            values[("cashier_host", aggr_rd)] = {"crawler_forensics"}
                    ep_url = ep.get("endpoint_url") or ""
                    meth = ep.get("method") or "POST"
                    if ep_url and ("api" in ep_url.lower() or "pay" in ep_url.lower()):
                        values[("api", _api_path(meth, ep_url, brand))] = {"crawler_forensics"}
                    vpa = ep.get("payee_vpa")
                    if vpa and "@" in vpa:
                        values[("upi", vpa.lower().strip())] = {"crawler_forensics"}

            # APK checksums
            for apk in cf.get("apks") or []:
                if isinstance(apk, dict) and apk.get("sha256"):
                    values[("bundle", apk["sha256"])] = {"apk_manifest"}

        except Exception as e:
            logger.debug(f"Error parsing crawler_forensics.json for task {task_id}: {e}")

    # Fallback domain resolution from video_tasks metadata
    if not domain and task_meta:
        turl = task_meta.get("target_url")
        fn = task_meta.get("original_filename")
        if turl:
            first_url = turl if "://" in turl else f"https://{turl}"
            dom_candidate = urlparse(first_url).hostname
            if dom_candidate:
                domain = reg_domain(dom_candidate)
        if not domain and fn:
            m = re.search(r"^\d+_([a-zA-Z0-9.-]+\.[a-zA-Z]{2,})", fn)
            if m:
                domain = reg_domain(m.group(1))

    # Perceptual screenshot hash (dHash) from first non-blank frame
    frames_dir = os.path.join(td, "frames")
    if os.path.isdir(frames_dir):
        for i in range(4):  # Check frame0 through frame3
            fp_img = os.path.join(frames_dir, f"frame{i}.jpg")
            if os.path.exists(fp_img):
                try:
                    with open(fp_img, "rb") as f_in:
                        dh = dhash(f_in.read())
                    # Skip completely blank (all-0 or all-1) frames
                    if dh != 0 and dh != 0xFFFFFFFFFFFFFFFF:
                        values[("shot", f"{dh:016x}")] = {"frame_dhash"}
                        break
                except Exception:
                    pass

    if domain and (domain == "localhost" or "." not in domain):
        domain = None

    return {
        "task_id": task_id,
        "domain": domain,
        "title": title or (f"{domain.capitalize()} Betting Platform" if domain else None),
        "first_url": first_url or (f"https://{domain}" if domain else None),
        "values": values,
    }


def backfill_all(dry_run: bool = False, rescore_only: bool = False):
    ensure_tables()
    sim_session = SimSessionLocal()

    if rescore_only:
        logger.info("Rescore-only requested. Re-computing all pairwise similarity scores...")
        num_sites = rescore(sim_session)
        logger.info(f"Successfully rescored all pairs across {num_sites} sites.")
        sim_session.close()
        return

    video_db_url = os.environ.get("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/video_analysis_db")
    logger.info("Connecting to video_analysis_db to fetch historical task metadata...")
    tasks_meta = get_video_tasks_metadata(video_db_url)
    logger.info(f"Loaded metadata for {len(tasks_meta)} video tasks.")

    outputs_dir = os.path.join(REPO_DIR, "outputs")
    candidate_task_ids = sorted(
        [int(os.path.basename(p)) for p in glob.glob(os.path.join(outputs_dir, "*")) if os.path.basename(p).isdigit()]
    )
    logger.info(f"Found {len(candidate_task_ids)} historical task output directories.")

    # Find existing captures in similarity database to prevent duplicates
    existing_capture_tasks = {
        row[0] for row in sim_session.query(CrawlCapture.task_id).filter(CrawlCapture.task_id.isnot(None)).all()
    }
    logger.info(f"Tasks already present in similarity database: {len(existing_capture_tasks)}")

    new_tasks_processed = 0
    new_sites_created = 0
    all_extracted_values = Counter()

    for tid in candidate_task_ids:
        # If task is already captured via live crawl, leave it untouched
        if tid in existing_capture_tasks:
            continue

        meta = tasks_meta.get(tid, {})
        data = extract_task_features(tid, meta, outputs_dir)

        domain = data["domain"]
        if not domain:
            continue

        values = data["values"]
        for k in values:
            all_extracted_values[k[0]] += 1

        new_tasks_processed += 1

        if not dry_run:
            now = utcnow()
            t_created = meta.get("created_at") or now
            t_completed = meta.get("completed_at") or t_created

            # 1. Create synthetic CrawlCapture
            uid = f"backfill-{tid}-{uuid.uuid4().hex[:8]}"
            cap = CrawlCapture(
                capture_uid=uid,
                task_id=tid,
                source="forensics_backfill",
                first_url=data["first_url"],
                last_url=data["first_url"],
                started_at=t_created,
                finished_at=t_completed,
                collector_version="backfill_v1",
            )
            sim_session.add(cap)
            sim_session.flush()

            # 2. Find or create Site
            site = _site_for(sim_session, domain, aliases=[])
            if data["title"] and not site.title:
                site.title = data["title"]
            site.last_seen_at = now
            sim_session.flush()

            # 3. Store parameter values
            if values:
                _store_values(sim_session, site, cap.id, values)

            # 4. Record SiteCapture
            sim_session.add(
                SiteCapture(
                    capture_id=cap.id,
                    site_id=site.id,
                    status="ok" if values else "empty",
                    extractor_version="backfill_v1",
                    processed_at=now,
                )
            )
            sim_session.commit()

    logger.info(f"Processed {new_tasks_processed} historical tasks.")
    logger.info("Summary of extracted parameters:")
    for kind, count in all_extracted_values.items():
        logger.info(f"  {kind:15s}: {count}")

    if dry_run:
        logger.info("[DRY RUN] No database writes were committed.")
        sim_session.close()
        return

    logger.info("Triggering pipeline.rescore() to compute all pairwise similarity links...")
    total_sites = rescore(sim_session)
    logger.info(f"Pairwise scoring complete! Total websites in catalog: {total_sites}")

    total_links = sim_session.query(SiteLink).count()
    logger.info(f"Total scored links in features.site_link: {total_links}")
    sim_session.close()


def main():
    parser = argparse.ArgumentParser(description="Backfill similarity database from historical crawl outputs.")
    parser.add_argument("--dry-run", action="store_true", help="Simulate feature extraction without writing to DB.")
    parser.add_argument("--rescore-only", action="store_true", help="Only rescore existing sites without ingestion.")
    args = parser.parse_args()

    backfill_all(dry_run=args.dry_run, rescore_only=args.rescore_only)


if __name__ == "__main__":
    main()
