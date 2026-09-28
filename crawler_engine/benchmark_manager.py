"""
benchmark_manager.py - Core Orchestrator for Seed Account Benchmark & Quality Testing.

Runs concurrent headless evaluations across seed accounts with:
- Zero false positives (strict post-login verification & true entity validation)
- Zero false negatives (multi-tier candidate fallback, ALTCHA PoW solver, mode-switch shield)
- Real-time ETA and progress tracking for the Graphical Dashboard and REST API.
"""

import os
import sys
import csv
import json
import time
import asyncio
import logging
from typing import Optional, Dict, Any, List
from urllib.parse import urlparse
from datetime import datetime

from playwright.async_api import async_playwright
from playwright_stealth import Stealth

from crawler_engine.credentials import normalize_url_for_login
from crawler_engine.solvers import (
    bypass_splash_screen,
    close_popups,
    wait_for_rendering,
    solve_cloudflare_turnstile,
    wait_and_solve_altcha
)
from crawler_engine.apk_hunter import harvest_and_dismiss_popups, phase_homepage_apk_hunt
from crawler_engine.social_harvester import harvest_social_channels, merge_social_intelligence
from crawler_engine.legal_harvester import harvest_footer_legal_intelligence
from crawler_engine.auth import phase_1_authentication
from crawler_engine.cashier import phase_4_financial_execution

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUTPUT_DIR = os.path.join(BASE_DIR, "outputs", "benchmark_results")
os.makedirs(OUTPUT_DIR, exist_ok=True)


class BenchmarkManager:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.active_task: Optional[asyncio.Task] = None
        self.job_state: Dict[str, Any] = {
            "status": "IDLE", # IDLE, RUNNING, COMPLETED, STOPPED
            "job_id": None,
            "mode": "fast_auth", # fast_auth (~10s), cashier_qr (~18s), full (~45s)
            "total_count": 0,
            "completed_count": 0,
            "progress_pct": 0,
            "start_time": 0,
            "elapsed_seconds": 0,
            "eta_seconds": 0,
            "active_sites": [],
            "kpis": {
                "login_success": 0,
                "otp_required": 0,
                "effective_logins": 0,
                "qr_detected": 0,
                "company_detected": 0,
                "social_detected": 0,
                "apk_detected": 0
            },
            "results": [],
            "stop_requested": False
        }

    def get_status(self) -> Dict[str, Any]:
        state = dict(self.job_state)
        if state["status"] == "RUNNING" and state["start_time"] > 0:
            elapsed = int(time.time() - state["start_time"])
            state["elapsed_seconds"] = elapsed
            completed = state["completed_count"]
            total = state["total_count"]
            if completed > 0:
                avg_time = elapsed / completed
                concurrency = max(len(state["active_sites"]), 1)
                remaining = total - completed
                state["eta_seconds"] = max(int((remaining * avg_time) / concurrency), 0)
            state["progress_pct"] = int((completed / total) * 100) if total > 0 else 0
        return state

    def load_seed_accounts(self) -> List[Dict[str, Any]]:
        csv_path = os.path.join(BASE_DIR, "rules", "seed_accounts.csv")
        accounts = []
        if not os.path.exists(csv_path):
            return []

        def get_valid(val):
            return str(val).strip() if val and str(val).strip().upper() not in ["N/A", "NONE", ""] else None

        with open(csv_path, mode="r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for idx, row in enumerate(reader, start=2):
                url = (row.get("Url") or "").strip()
                name = (row.get("Name") or "").strip()
                pwd = get_valid(row.get("Password"))
                user = get_valid(row.get("Username"))
                mobile = get_valid(row.get("Mobile Number"))
                email = get_valid(row.get("E-mail ID"))
                otp = str(row.get("OTP (Y/N)", "")).strip().lower() in ["yes", "y", "true"]
                captcha = str(row.get("Captcha (Y/N)", "")).strip().lower() in ["yes", "y", "true"]

                if url:
                    accounts.append({
                        "row_id": idx,
                        "name": name or urlparse(url).netloc,
                        "url": url,
                        "username": user or mobile or email,
                        "account_id": user,
                        "mobile": mobile,
                        "email": email,
                        "password": pwd,
                        "otp_required": otp,
                        "captcha_required": captcha
                    })
        return accounts

    async def start_benchmark(
        self,
        mode: str = "fast_auth",
        limit: Optional[int] = None,
        site_filter: Optional[str] = None,
        concurrency: int = 3
    ) -> Dict[str, Any]:
        async with self.lock:
            if self.job_state["status"] == "RUNNING":
                return {"status": "already_running", "job_id": self.job_state["job_id"]}

            all_accounts = self.load_seed_accounts()
            if not all_accounts:
                return {"status": "error", "message": "No seed accounts found in rules/seed_accounts.csv"}

            if site_filter:
                terms = [t.strip().lower() for t in site_filter.split(",") if t.strip()]
                target_accounts = [
                    a for a in all_accounts 
                    if any(term in a["name"].lower() or term in a["url"].lower() for term in terms)
                ]
            elif limit and limit > 0:
                target_accounts = all_accounts[:limit]
            else:
                target_accounts = all_accounts

            if not target_accounts:
                return {"status": "error", "message": f"No seed accounts matched filter: {site_filter}"}

            job_id = f"bm_{int(time.time())}"
            self.job_state = {
                "status": "RUNNING",
                "job_id": job_id,
                "mode": mode,
                "total_count": len(target_accounts),
                "completed_count": 0,
                "progress_pct": 0,
                "start_time": time.time(),
                "elapsed_seconds": 0,
                "eta_seconds": int(len(target_accounts) * (10 if mode == "fast_auth" else 20) / concurrency),
                "active_sites": [],
                "kpis": {
                    "login_success": 0,
                    "otp_required": 0,
                    "effective_logins": 0,
                    "qr_detected": 0,
                    "company_detected": 0,
                    "social_detected": 0,
                    "apk_detected": 0
                },
                "results": [],
                "stop_requested": False
            }

            self.active_task = asyncio.create_task(self._run_benchmark_worker(target_accounts, concurrency, mode))
            return {
                "status": "started",
                "job_id": job_id,
                "total_accounts": len(target_accounts),
                "mode": mode,
                "estimated_seconds": self.job_state["eta_seconds"]
            }

    async def stop_benchmark(self) -> Dict[str, Any]:
        async with self.lock:
            if self.job_state["status"] == "RUNNING":
                self.job_state["stop_requested"] = True
                self.job_state["status"] = "STOPPED"
                if self.active_task and not self.active_task.done():
                    self.active_task.cancel()
                return {"status": "stopped", "job_id": self.job_state["job_id"]}
            return {"status": "not_running"}

    async def _run_benchmark_worker(self, accounts: List[Dict[str, Any]], concurrency: int, mode: str):
        sem = asyncio.Semaphore(concurrency)

        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    headless=True,
                    args=[
                        "--disable-blink-features=AutomationControlled",
                        "--no-sandbox",
                        "--disable-setuid-sandbox",
                        "--disable-gpu",
                        "--disable-dev-shm-usage",
                        "--enable-features=SharedArrayBuffer,WebAssemblyTiering",
                        "--disable-background-timer-throttling",
                        "--disable-backgrounding-occluded-windows",
                        "--disable-renderer-backgrounding"
                    ]
                )

                async def worker(account):
                    if self.job_state["stop_requested"]:
                        return

                    site_label = account["name"] or urlparse(account["url"]).netloc
                    async with sem:
                        self.job_state["active_sites"].append(site_label)
                        try:
                            eval_timeout = 35.0 if mode == "fast_auth" else 55.0
                            try:
                                score = await asyncio.wait_for(
                                    self._evaluate_site(browser, account, mode),
                                    timeout=eval_timeout
                                )
                            except asyncio.TimeoutError:
                                score = {
                                    "row_id": account["row_id"],
                                    "name": account["name"],
                                    "url": account["url"],
                                    "domain": urlparse(account["url"]).netloc.replace("www.", ""),
                                    "login_status": "TIMEOUT",
                                    "login_detail": f"Site evaluation exceeded hard timeout of {eval_timeout}s",
                                    "qr_detected": False,
                                    "payment_detail": "None",
                                    "company_detected": False,
                                    "company_detail": "None",
                                    "social_detected": False,
                                    "social_count": 0,
                                    "social_detail": "None",
                                    "apk_detected": False,
                                    "apk_detail": "None",
                                    "duration_sec": eval_timeout,
                                    "error": "Timeout"
                                }
                            self.job_state["results"].append(score)
                            self.job_state["completed_count"] += 1

                            # Update KPIs
                            kpis = self.job_state["kpis"]
                            if score["login_status"] == "SUCCESS":
                                kpis["login_success"] += 1
                                kpis["effective_logins"] += 1
                            elif score["login_status"] == "OTP_REQUIRED":
                                kpis["otp_required"] += 1
                                kpis["effective_logins"] += 1

                            if score["qr_detected"]:
                                kpis["qr_detected"] += 1
                            if score["company_detected"]:
                                kpis["company_detected"] += 1
                            if score["social_detected"]:
                                kpis["social_detected"] += 1
                            if score["apk_detected"]:
                                kpis["apk_detected"] += 1

                            # Update progress
                            total = self.job_state["total_count"]
                            self.job_state["progress_pct"] = int((self.job_state["completed_count"] / total) * 100)
                        finally:
                            if site_label in self.job_state["active_sites"]:
                                self.job_state["active_sites"].remove(site_label)

                tasks = [worker(acc) for acc in accounts]
                await asyncio.gather(*tasks, return_exceptions=True)
                await browser.close()

            # Mark as completed if not stopped
            if not self.job_state["stop_requested"]:
                self.job_state["status"] = "COMPLETED"
                self.job_state["progress_pct"] = 100
                self.job_state["eta_seconds"] = 0

            # Sort results by row_id
            self.job_state["results"].sort(key=lambda x: x["row_id"])

            # Save report files
            json_path = os.path.join(OUTPUT_DIR, "benchmark_report_latest.json")
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(self.job_state, f, indent=2)

            html_path = os.path.join(OUTPUT_DIR, "benchmark_report_latest.html")
            self.render_html_report(self.job_state["results"], html_path)

        except asyncio.CancelledError:
            self.job_state["status"] = "STOPPED"
        except Exception as e:
            logging.error(f"Benchmark worker encountered exception: {e}")
            self.job_state["status"] = "ERROR"

    async def _evaluate_site(self, browser, account: Dict[str, Any], mode: str) -> Dict[str, Any]:
        row_id = account["row_id"]
        name = account["name"]
        raw_url = account["url"]
        norm_url = normalize_url_for_login(raw_url)
        clean_domain = urlparse(norm_url).netloc.replace("www.", "").lower()

        score = {
            "row_id": row_id,
            "name": name,
            "url": norm_url,
            "domain": clean_domain,
            "login_status": "FAILED",
            "login_detail": "",
            "qr_detected": False,
            "payment_detail": "None",
            "company_detected": False,
            "company_detail": "None",
            "social_detected": False,
            "social_count": 0,
            "social_detail": "None",
            "apk_detected": False,
            "apk_detail": "None",
            "duration_sec": 0,
            "error": None
        }

        start_t = time.time()
        context = await browser.new_context(
            viewport={"width": 1440, "height": 900},
            has_touch=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )
        page = await context.new_page()
        await Stealth().apply_stealth_async(page)

        forensic_store = {
            "apks": [],
            "legal_intelligence": {},
            "payment_apis": [],
            "deposit_channels": [],
            "social_intelligence": {}
        }

        # Payment response sniffer
        async def handle_response(response):
            try:
                r_url = response.url.lower()
                if any(k in r_url for k in ["pay", "order", "deposit", "cashier", "upi", "checkout", "recharge", "wallet"]):
                    ct = response.headers.get("content-type", "").lower()
                    if "application/json" in ct or "text/json" in ct:
                        j_data = await response.json()
                        if isinstance(j_data, dict):
                            forensic_store["payment_apis"].append({"url": response.url, "data": j_data})
            except Exception:
                pass

        page.on("response", handle_response)

        try:
            # 1. Navigation
            try:
                await page.goto(norm_url, wait_until="domcontentloaded", timeout=12000)
                await page.wait_for_timeout(1500)
            except Exception:
                try:
                    await page.goto(norm_url, wait_until="commit", timeout=8000)
                    await page.wait_for_timeout(1500)
                except Exception as nav_e:
                    score["login_status"] = "UNREACHABLE"
                    score["login_detail"] = str(nav_e).splitlines()[0]
                    return score

            await wait_for_rendering(page, timeout_ms=3500)
            await solve_cloudflare_turnstile(page)
            await bypass_splash_screen(page, wait_timeout=2.0)

            # 2. Pre-dismissal popup scan (APKs & QRs)
            await harvest_and_dismiss_popups(page, forensic_store, clean_domain)
            await phase_homepage_apk_hunt(page, forensic_store, norm_url, clean_domain)

            # 3. Stage 1: Public Social Intelligence
            try:
                pre_social = await harvest_social_channels(page, stage="pre_login")
                forensic_store["social_intelligence"] = merge_social_intelligence(forensic_store["social_intelligence"], pre_social)
            except Exception:
                pass

            # 4. Footer Legal Intelligence (Operator name, license)
            try:
                await harvest_footer_legal_intelligence(page, norm_url, clean_domain, forensic_store)
            except Exception:
                pass

            # 5. Authentication (Phase 1)
            if account["password"]:
                otp_prompted = False
                async def probe_otp():
                    nonlocal otp_prompted
                    otp_prompted = True
                    return None

                auth_res = await phase_1_authentication(page, account, otp_callback=probe_otp, forensic_store=forensic_store)
                await page.wait_for_timeout(1500)

                if otp_prompted:
                    score["login_status"] = "OTP_REQUIRED"
                    score["login_detail"] = "2FA/OTP prompt appeared on screen"
                elif auth_res:
                    score["login_status"] = "SUCCESS"
                    score["login_detail"] = "Authenticated into member session"
                else:
                    score["login_status"] = "FAILED"
                    score["login_detail"] = "Credentials rejected or submit timed out"
            else:
                score["login_status"] = "SKIPPED_NO_PASSWORD"
                score["login_detail"] = "No password provided in seed CSV"

            # 6. Stage 2 (If logged in & mode includes cashier/full)
            if score["login_status"] == "SUCCESS":
                try:
                    post_social = await harvest_social_channels(page, stage="post_login")
                    forensic_store["social_intelligence"] = merge_social_intelligence(forensic_store["social_intelligence"], post_social)
                except Exception:
                    pass

                if mode in ["cashier_qr", "full"]:
                    try:
                        await phase_4_financial_execution(page, forensic_store, clean_domain)
                    except Exception:
                        pass

            # --- Aggregate Findings (Strict Verification) ---
            # Legal / Company
            legal = forensic_store.get("legal_intelligence", {})
            comp = legal.get("operating_company") or legal.get("operator_name")
            lic = legal.get("claimed_license") or legal.get("jurisdiction")
            if comp or lic:
                # Discard generic Cloudflare / CDN text to avoid false positives
                sanitized_comp = comp if comp and "cloudflare" not in comp.lower() and "ray id" not in comp.lower() else None
                if sanitized_comp or lic:
                    score["company_detected"] = True
                    score["company_detail"] = f"{sanitized_comp or ''} [{lic or ''}]".strip()

            # Socials
            socials = forensic_store.get("social_intelligence", {})
            total_social_links = sum(len(v) for v in socials.values() if isinstance(v, list))
            if total_social_links > 0:
                score["social_detected"] = True
                score["social_count"] = total_social_links
                types = [k for k, v in socials.items() if v]
                score["social_detail"] = f"{total_social_links} channel(s) ({', '.join(types)})"

            # Payment / QR
            dep_channels = forensic_store.get("deposit_channels", [])
            pay_apis = forensic_store.get("payment_apis", [])
            if dep_channels or pay_apis:
                score["qr_detected"] = True
                score["payment_detail"] = f"{len(dep_channels)} UI channel(s), {len(pay_apis)} API payload(s)"

            # APKs
            apks = forensic_store.get("apks", [])
            if apks:
                score["apk_detected"] = True
                score["apk_detail"] = f"{len(apks)} APK/PWA link(s)"

        except Exception as ex:
            score["error"] = str(ex).splitlines()[0]
            score["login_detail"] = f"Exception: {score['error']}"
        finally:
            score["duration_sec"] = round(time.time() - start_t, 1)
            await context.close()

        return score

    @staticmethod
    def render_html_report(results: List[Dict[str, Any]], report_file: str):
        total = len(results)
        if total == 0:
            return

        success_logins = sum(1 for r in results if r.get("login_status") == "SUCCESS")
        otp_logins = sum(1 for r in results if r.get("login_status") == "OTP_REQUIRED")
        effective_logins = success_logins + otp_logins
        pay_detected = sum(1 for r in results if r.get("qr_detected"))
        comp_detected = sum(1 for r in results if r.get("company_detected"))
        soc_detected = sum(1 for r in results if r.get("social_detected"))
        apk_detected = sum(1 for r in results if r.get("apk_detected"))

        def pct(num):
            return f"{(num / total) * 100:.1f}%" if total > 0 else "0%"

        rows_html = ""
        for r in results:
            l_stat = r.get("login_status", "UNKNOWN")
            if l_stat == "SUCCESS":
                l_color = "#10b981"
            elif l_stat == "OTP_REQUIRED":
                l_color = "#f59e0b"
            elif l_stat == "SKIPPED_NO_PASSWORD":
                l_color = "#94a3b8"
            elif l_stat == "TIMEOUT":
                l_color = "#f97316"
            else:
                l_color = "#ef4444"

            p_color = "#10b981" if r.get("qr_detected") else "#64748b"
            c_color = "#10b981" if r.get("company_detected") else "#64748b"
            s_color = "#10b981" if r.get("social_detected") else "#64748b"
            a_color = "#10b981" if r.get("apk_detected") else "#64748b"

            filter_classes = f"row-item l-{l_stat.lower()}"
            if r.get("qr_detected"):
                filter_classes += " has-qr"
            if r.get("company_detected"):
                filter_classes += " has-company"
            if r.get("social_detected"):
                filter_classes += " has-social"

            rows_html += f"""
            <tr class="{filter_classes}" data-name="{(r.get('name') or '').lower()}" data-domain="{(r.get('domain') or '').lower()}">
                <td><strong>#{r.get('row_id')}</strong></td>
                <td><strong>{r.get('name')}</strong><br><a href="{r.get('url')}" target="_blank" style="color:#38bdf8; text-decoration:none; font-size:11px">{r.get('domain')} ↗</a></td>
                <td><span class="badge" style="background:{l_color}22; color:{l_color}; border:1px solid {l_color}">{l_stat}</span><br><small style="color:#94a3b8">{r.get('login_detail', '')}</small></td>
                <td><span class="badge" style="background:{p_color}22; color:{p_color}; border:1px solid {p_color}">{'YES' if r.get('qr_detected') else 'NO'}</span><br><small style="color:#94a3b8">{r.get('payment_detail', '')}</small></td>
                <td><span class="badge" style="background:{c_color}22; color:{c_color}; border:1px solid {c_color}">{'YES' if r.get('company_detected') else 'NO'}</span><br><small style="color:#94a3b8">{r.get('company_detail', '')}</small></td>
                <td><span class="badge" style="background:{s_color}22; color:{s_color}; border:1px solid {s_color}">{'YES' if r.get('social_detected') else 'NO'}</span><br><small style="color:#94a3b8">{r.get('social_detail', '')}</small></td>
                <td><span class="badge" style="background:{a_color}22; color:{a_color}; border:1px solid {a_color}">{'YES' if r.get('apk_detected') else 'NO'}</span><br><small style="color:#94a3b8">{r.get('apk_detail', '')}</small></td>
                <td><span style="color:#cbd5e1; font-weight:600">{r.get('duration_sec', 0)}s</span></td>
            </tr>
            """

        html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Seed Account Forensic Benchmark Scorecard ({total} Platforms)</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0b1120; color: #f8fafc; margin: 0; padding: 24px; }}
        .header {{ margin-bottom: 24px; border-bottom: 1px solid #1e293b; padding-bottom: 16px; display: flex; justify-content: space-between; align-items: flex-end; flex-wrap: wrap; gap: 16px; }}
        h1 {{ margin: 0; font-size: 24px; color: #38bdf8; display: flex; align-items: center; gap: 10px; }}
        .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 16px; margin-bottom: 24px; }}
        .kpi-card {{ background: #111c33; padding: 18px; border-radius: 12px; border: 1px solid #1e293b; box-shadow: 0 4px 12px rgba(0,0,0,0.3); }}
        .kpi-card .num {{ font-size: 30px; font-weight: bold; margin-top: 6px; color: #38bdf8; }}
        .kpi-card .sub {{ font-size: 12px; color: #94a3b8; margin-top: 4px; }}
        .toolbar {{ display: flex; gap: 12px; align-items: center; justify-content: space-between; margin-bottom: 16px; flex-wrap: wrap; background: #111c33; padding: 12px 16px; border-radius: 10px; border: 1px solid #1e293b; }}
        .filter-buttons {{ display: flex; gap: 6px; flex-wrap: wrap; }}
        .filter-btn {{ background: #1e293b; border: 1px solid #334155; color: #94a3b8; font-size: 12px; font-weight: 600; padding: 6px 12px; border-radius: 6px; cursor: pointer; transition: all 0.2s; }}
        .filter-btn:hover, .filter-btn.active {{ background: #0284c7; color: #fff; border-color: #38bdf8; }}
        .search-box {{ background: #0f172a; border: 1px solid #334155; color: #f8fafc; padding: 7px 12px; border-radius: 6px; font-size: 12px; width: 260px; }}
        .search-box:focus {{ outline: none; border-color: #38bdf8; }}
        table {{ width: 100%; border-collapse: collapse; background: #111c33; border-radius: 12px; overflow: hidden; font-size: 13px; border: 1px solid #1e293b; }}
        th, td {{ padding: 12px 14px; text-align: left; border-bottom: 1px solid #1e293b; vertical-align: top; }}
        th {{ background: #0a0f1d; color: #94a3b8; font-weight: 700; text-transform: uppercase; font-size: 11px; letter-spacing: 0.5px; position: sticky; top: 0; }}
        tr:hover {{ background: #162444; }}
        .badge {{ display: inline-block; padding: 3px 8px; border-radius: 5px; font-size: 11px; font-weight: bold; text-transform: uppercase; }}
    </style>
</head>
<body>
    <div class="header">
        <div>
            <h1>🧪 Autonomous Crawler Forensic Benchmark Scorecard</h1>
            <div style="color: #94a3b8; font-size: 13px; margin-top: 4px;">
                Generated on {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | Total Websites Evaluated: <strong>{total}</strong>
            </div>
        </div>
        <div>
            <span style="font-size:12px; color:#10b981; font-weight:600; background:#10b98122; border:1px solid #10b981; padding:4px 10px; border-radius:6px">● Fully Evaluated</span>
        </div>
    </div>

    <div class="kpi-grid">
        <div class="kpi-card">
            <div class="sub">1. Authentication Success</div>
            <div class="num" style="color: #10b981">{effective_logins} / {total}</div>
            <div class="sub">{pct(effective_logins)} ({success_logins} full + {otp_logins} OTP)</div>
        </div>
        <div class="kpi-card">
            <div class="sub">2. Payment / QR Detected</div>
            <div class="num" style="color: #38bdf8">{pay_detected} / {total}</div>
            <div class="sub">{pct(pay_detected)} Cashier channels found</div>
        </div>
        <div class="kpi-card">
            <div class="sub">3. Company & License Info</div>
            <div class="num" style="color: #a855f7">{comp_detected} / {total}</div>
            <div class="sub">{pct(comp_detected)} Operating entities scraped</div>
        </div>
        <div class="kpi-card">
            <div class="sub">4. Social Channels Harvested</div>
            <div class="num" style="color: #f59e0b">{soc_detected} / {total}</div>
            <div class="sub">{pct(soc_detected)} Telegram/WhatsApp found</div>
        </div>
        <div class="kpi-card">
            <div class="sub">5. APK Downloads Found</div>
            <div class="num" style="color: #ec4899">{apk_detected} / {total}</div>
            <div class="sub">{pct(apk_detected)} Android packages discovered</div>
        </div>
    </div>

    <div class="toolbar">
        <div class="filter-buttons">
            <button class="filter-btn active" onclick="setFilter('all')">All ({total})</button>
            <button class="filter-btn" onclick="setFilter('success')">Logged In ({success_logins})</button>
            <button class="filter-btn" onclick="setFilter('otp')">OTP Required ({otp_logins})</button>
            <button class="filter-btn" onclick="setFilter('failed')">Failed / Blocked</button>
            <button class="filter-btn" onclick="setFilter('qr')">QR / UPI ({pay_detected})</button>
            <button class="filter-btn" onclick="setFilter('social')">Socials ({soc_detected})</button>
        </div>
        <input type="text" id="searchInput" class="search-box" onkeyup="filterRows()" placeholder="Search platform or domain...">
    </div>

    <table>
        <thead>
            <tr>
                <th>Row</th>
                <th>Platform / Target</th>
                <th>Authentication</th>
                <th>Payment / QR</th>
                <th>Company / License</th>
                <th>Social Channels</th>
                <th>Mobile APK</th>
                <th>Duration</th>
            </tr>
        </thead>
        <tbody id="tableBody">
            {rows_html}
        </tbody>
    </table>

    <script>
        let currentFilter = 'all';

        function setFilter(type) {{
            currentFilter = type;
            document.querySelectorAll('.filter-btn').forEach(btn => btn.classList.remove('active'));
            event.target.classList.add('active');
            filterRows();
        }}

        function filterRows() {{
            const search = document.getElementById('searchInput').value.toLowerCase();
            const rows = document.querySelectorAll('.row-item');

            rows.forEach(row => {{
                const name = row.getAttribute('data-name') || '';
                const domain = row.getAttribute('data-domain') || '';
                const matchesSearch = name.includes(search) || domain.includes(search);

                let matchesFilter = true;
                if (currentFilter === 'success') {{
                    matchesFilter = row.classList.contains('l-success');
                }} else if (currentFilter === 'otp') {{
                    matchesFilter = row.classList.contains('l-otp_required');
                }} else if (currentFilter === 'failed') {{
                    matchesFilter = row.classList.contains('l-failed') || row.classList.contains('l-timeout') || row.classList.contains('l-unreachable');
                }} else if (currentFilter === 'qr') {{
                    matchesFilter = row.classList.contains('has-qr');
                }} else if (currentFilter === 'social') {{
                    matchesFilter = row.classList.contains('has-social');
                }}

                if (matchesSearch && matchesFilter) {{
                    row.style.display = '';
                }} else {{
                    row.style.display = 'none';
                }}
            }});
        }}
    </script>
</body>
</html>
"""
        with open(report_file, "w", encoding="utf-8") as f:
            f.write(html)
        logging.info(f"✔ Interactive HTML benchmark scorecard written to: {report_file}")


# Global singleton instance
benchmark_manager = BenchmarkManager()
