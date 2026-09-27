#!/usr/bin/env python3
"""
benchmark_seed_accounts.py - Automated Forensic Benchmark & Regression Test Suite.

Evaluates crawler performance across seed accounts against 5 Key Forensic KPIs:
1. Login Success Rate
2. Payment / QR Code / UPI VPA Detection
3. Company Name / Operating Entity / License Extraction
4. Social Footprint (Telegram, WhatsApp, etc.) Harvesting
5. APK Download Discovery

Usage:
    python scripts/benchmark_seed_accounts.py --limit 5
    python scripts/benchmark_seed_accounts.py --site puntit
    python scripts/benchmark_seed_accounts.py --all --concurrency 3
"""

import os
import sys
import csv
import json
import time
import argparse
import asyncio
import logging
from urllib.parse import urlparse
from datetime import datetime

# Add project root to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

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
from crawler_engine.apk_hunter import inspect_and_harvest_dialog_apks, harvest_and_dismiss_popups
from crawler_engine.social_harvester import harvest_social_channels, merge_social_intelligence
from crawler_engine.legal_harvester import harvest_footer_legal_intelligence
from crawler_engine.auth import phase_1_authentication
from crawler_engine.cashier import phase_4_financial_execution

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

OUTPUT_DIR = os.path.join(BASE_DIR, "outputs", "benchmark_results")
os.makedirs(OUTPUT_DIR, exist_ok=True)


def get_valid(val):
    return str(val).strip() if val and str(val).strip().upper() not in ["N/A", "NONE", ""] else None


def load_seed_accounts():
    csv_path = os.path.join(BASE_DIR, "rules", "seed_accounts.csv")
    accounts = []
    if not os.path.exists(csv_path):
        logging.error(f"Seed accounts CSV not found at {csv_path}")
        return []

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


async def evaluate_single_site(browser, account, timeout_sec=30):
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
        logging.info(f"[{row_id}] 🌐 Navigating to {norm_url} ({name})...")
        try:
            await page.goto(norm_url, wait_until="domcontentloaded", timeout=15000)
            await page.wait_for_timeout(1500)
        except Exception:
            try:
                await page.goto(norm_url, wait_until="commit", timeout=10000)
                await page.wait_for_timeout(2000)
            except Exception as nav_e:
                score["login_status"] = "UNREACHABLE"
                score["login_detail"] = str(nav_e).splitlines()[0]
                return score

        await wait_for_rendering(page, timeout_ms=4000)
        await solve_cloudflare_turnstile(page)
        await bypass_splash_screen(page, wait_timeout=2.0)

        # 1. Pre-dismissal popup APK & Promo harvest
        await harvest_and_dismiss_popups(page, forensic_store, clean_domain)

        # 2. Stage 1: Public Social Intelligence
        try:
            pre_social = await harvest_social_channels(page, stage="pre_login")
            forensic_store["social_intelligence"] = merge_social_intelligence(forensic_store["social_intelligence"], pre_social)
        except Exception as soc_e:
            logging.debug(f"Pre-social harvest notice: {soc_e}")

        # 3. Footer Legal Intelligence (Company, Jurisdiction, License)
        try:
            await harvest_footer_legal_intelligence(page, forensic_store)
        except Exception as leg_e:
            logging.debug(f"Footer legal harvest notice: leg_e")

        # 4. Authentication (Phase 1)
        if account["password"]:
            otp_prompted = False
            async def probe_otp():
                nonlocal otp_prompted
                otp_prompted = True
                return None

            auth_res = await phase_1_authentication(page, account, otp_callback=probe_otp, forensic_store=forensic_store)
            await page.wait_for_timeout(2000)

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

        # 5. Stage 2: Post-Login Social Harvesting
        if score["login_status"] == "SUCCESS":
            try:
                post_social = await harvest_social_channels(page, stage="post_login")
                forensic_store["social_intelligence"] = merge_social_intelligence(forensic_store["social_intelligence"], post_social)
            except Exception:
                pass

            # 6. Cashier & Payment QR Traversal
            try:
                await phase_4_financial_execution(page, forensic_store, clean_domain)
            except Exception as cash_e:
                logging.debug(f"Cashier traversal notice: {cash_e}")

        # --- Aggregate Forensic Scores ---
        # A. Legal / Company
        legal = forensic_store.get("legal_intelligence", {})
        comp = legal.get("operating_company") or legal.get("operator_name")
        lic = legal.get("claimed_license") or legal.get("jurisdiction")
        if comp or lic:
            score["company_detected"] = True
            score["company_detail"] = f"{comp or ''} [{lic or ''}]".strip()

        # B. Social Channels
        socials = forensic_store.get("social_intelligence", {})
        total_social_links = sum(len(v) for v in socials.values() if isinstance(v, list))
        if total_social_links > 0:
            score["social_detected"] = True
            score["social_count"] = total_social_links
            types = [k for k, v in socials.items() if v]
            score["social_detail"] = f"{total_social_links} link(s) ({', '.join(types)})"

        # C. Payment / QR Code
        dep_channels = forensic_store.get("deposit_channels", [])
        pay_apis = forensic_store.get("payment_apis", [])
        if dep_channels or pay_apis:
            score["qr_detected"] = True
            score["payment_detail"] = f"{len(dep_channels)} UI channel(s), {len(pay_apis)} API payload(s)"

        # D. APK Detection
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

    logging.info(
        f"[{row_id}] Finished '{name}': Login={score['login_status']}, "
        f"Pay/QR={score['qr_detected']}, Company={score['company_detected']}, "
        f"Socials={score['social_detected']} ({score['social_count']}), APK={score['apk_detected']} ({score['duration_sec']}s)"
    )
    return score


def render_html_report(results, report_file):
    total = len(results)
    if total == 0:
        return

    success_logins = sum(1 for r in results if r["login_status"] == "SUCCESS")
    otp_logins = sum(1 for r in results if r["login_status"] == "OTP_REQUIRED")
    effective_logins = success_logins + otp_logins
    pay_detected = sum(1 for r in results if r["qr_detected"])
    comp_detected = sum(1 for r in results if r["company_detected"])
    soc_detected = sum(1 for r in results if r["social_detected"])
    apk_detected = sum(1 for r in results if r["apk_detected"])

    def pct(num):
        return f"{(num / total) * 100:.1f}%" if total > 0 else "0%"

    rows_html = ""
    for r in results:
        l_color = "#10b981" if r["login_status"] == "SUCCESS" else ("#f59e0b" if r["login_status"] == "OTP_REQUIRED" else "#ef4444")
        p_color = "#10b981" if r["qr_detected"] else "#64748b"
        c_color = "#10b981" if r["company_detected"] else "#64748b"
        s_color = "#10b981" if r["social_detected"] else "#64748b"
        a_color = "#10b981" if r["apk_detected"] else "#64748b"

        rows_html += f"""
        <tr>
            <td><strong>#{r['row_id']}</strong></td>
            <td><strong>{r['name']}</strong><br><small style="color:#94a3b8">{r['domain']}</small></td>
            <td><span class="badge" style="background:{l_color}22; color:{l_color}; border:1px solid {l_color}">{r['login_status']}</span><br><small>{r['login_detail']}</small></td>
            <td><span class="badge" style="background:{p_color}22; color:{p_color}; border:1px solid {p_color}">{'YES' if r['qr_detected'] else 'NO'}</span><br><small>{r['payment_detail']}</small></td>
            <td><span class="badge" style="background:{c_color}22; color:{c_color}; border:1px solid {c_color}">{'YES' if r['company_detected'] else 'NO'}</span><br><small>{r['company_detail']}</small></td>
            <td><span class="badge" style="background:{s_color}22; color:{s_color}; border:1px solid {s_color}">{'YES' if r['social_detected'] else 'NO'}</span><br><small>{r['social_detail']}</small></td>
            <td><span class="badge" style="background:{a_color}22; color:{a_color}; border:1px solid {a_color}">{'YES' if r['apk_detected'] else 'NO'}</span></td>
            <td>{r['duration_sec']}s</td>
        </tr>
        """

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Seed Account Forensic Benchmark Scorecard</title>
    <style>
        body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 24px; }}
        h1 {{ margin-top: 0; font-size: 24px; color: #38bdf8; display: flex; align-items: center; gap: 8px; }}
        .header {{ margin-bottom: 24px; border-bottom: 1px solid #334155; padding-bottom: 16px; }}
        .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 28px; }}
        .kpi-card {{ background: #1e293b; padding: 18px; border-radius: 8px; border: 1px solid #334155; }}
        .kpi-card .num {{ font-size: 28px; font-weight: bold; margin-top: 4px; color: #38bdf8; }}
        .kpi-card .sub {{ font-size: 13px; color: #94a3b8; }}
        table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 8px; overflow: hidden; font-size: 13px; }}
        th, td {{ padding: 12px 14px; text-align: left; border-bottom: 1px solid #334155; }}
        th {{ background: #0f172a; color: #94a3b8; font-weight: 600; text-transform: uppercase; font-size: 11px; }}
        tr:hover {{ background: #243248; }}
        .badge {{ display: inline-block; padding: 3px 8px; border-radius: 4px; font-size: 11px; font-weight: bold; text-transform: uppercase; }}
    </style>
</head>
<body>
    <div class="header">
        <h1>📊 Autonomous Crawler Forensic Benchmark Scorecard</h1>
        <div style="color: #94a3b8; font-size: 13px;">Generated on {datetime.now().strftime("%Y-%m-%d %H:%M:%S")} | Total Websites Evaluated: <strong>{total}</strong></div>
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

    <table>
        <thead>
            <tr>
                <th>Row</th>
                <th>Platform / Domain</th>
                <th>Authentication</th>
                <th>Payment / QR</th>
                <th>Company / License</th>
                <th>Socials</th>
                <th>APK</th>
                <th>Duration</th>
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>
</body>
</html>
"""
    with open(report_file, "w", encoding="utf-8") as f:
        f.write(html)
    logging.info(f"✔ Interactive HTML benchmark scorecard written to: {report_file}")


def print_cli_summary_table(results):
    total = len(results)
    if total == 0:
        return

    success_logins = sum(1 for r in results if r["login_status"] == "SUCCESS")
    otp_logins = sum(1 for r in results if r["login_status"] == "OTP_REQUIRED")
    effective_logins = success_logins + otp_logins
    pay_detected = sum(1 for r in results if r["qr_detected"])
    comp_detected = sum(1 for r in results if r["company_detected"])
    soc_detected = sum(1 for r in results if r["social_detected"])
    apk_detected = sum(1 for r in results if r["apk_detected"])

    def pct(num):
        return f"{(num / total) * 100:.1f}%"

    print("\n" + "=" * 90)
    print("                FORENSIC BENCHMARK SCORECARD ACROSS SEED ACCOUNTS                ")
    print("=" * 90)
    print(f"Total Evaluated Platforms: {total}\n")
    print(f"{'Key Performance Indicator (KPI)':<45} | {'Detected':<12} | {'Pass Rate':<10}")
    print("-" * 90)
    print(f"1. Authentication Success (Full Login)         | {success_logins:>4} / {total:<5} | {pct(success_logins):>9}")
    print(f"   -- Plus OTP/2FA Interceptions Detected     | {otp_logins:>4} / {total:<5} | {pct(otp_logins):>9}")
    print(f"   == Effective Credential Acceptance Rate     | {effective_logins:>4} / {total:<5} | {pct(effective_logins):>9}")
    print(f"2. Payment Gateway / QR Code Extraction        | {pay_detected:>4} / {total:<5} | {pct(pay_detected):>9}")
    print(f"3. Company Name & Regulatory License Harvested | {comp_detected:>4} / {total:<5} | {pct(comp_detected):>9}")
    print(f"4. Social Support Footprint (Telegram/WA)      | {soc_detected:>4} / {total:<5} | {pct(soc_detected):>9}")
    print(f"5. Mobile APK / PWA Download Detected          | {apk_detected:>4} / {total:<5} | {pct(apk_detected):>9}")
    print("=" * 90)

    print("\nDetailed Per-Website Results:")
    print(f"{'Row':<4} | {'Target Name':<16} | {'Domain':<24} | {'Login':<10} | {'Pay/QR':<8} | {'Legal':<8} | {'Social':<8} | {'APK':<5}")
    print("-" * 90)
    for r in results:
        l_stat = "SUCCESS" if r["login_status"] == "SUCCESS" else ("OTP" if r["login_status"] == "OTP_REQUIRED" else "FAIL")
        p_stat = "YES" if r["qr_detected"] else "NO"
        c_stat = "YES" if r["company_detected"] else "NO"
        s_stat = f"{r['social_count']} link" if r["social_detected"] else "NO"
        a_stat = "YES" if r["apk_detected"] else "NO"
        print(f"{r['row_id']:<4} | {r['name'][:16]:<16} | {r['domain'][:24]:<24} | {l_stat:<10} | {p_stat:<8} | {c_stat:<8} | {s_stat:<8} | {a_stat:<5}")
    print("=" * 90 + "\n")


async def main():
    parser = argparse.ArgumentParser(description="Seed Account Forensic Benchmark Suite")
    parser.add_argument("--limit", type=int, default=None, help="Number of seed accounts to evaluate")
    parser.add_argument("--site", type=str, default=None, help="Evaluate a specific site name or domain substring")
    parser.add_argument("--all", action="store_true", help="Evaluate all seed accounts")
    parser.add_argument("--concurrency", type=int, default=3, help="Concurrent browser workers (default: 3)")
    args = parser.parse_args()

    all_accounts = load_seed_accounts()
    if not all_accounts:
        print("No seed accounts found.")
        return

    # Filter target accounts
    if args.site:
        target_term = args.site.lower()
        accounts = [a for a in all_accounts if target_term in a["name"].lower() or target_term in a["url"].lower()]
        if not accounts:
            print(f"No seed accounts matched '{args.site}'.")
            return
    elif args.limit:
        accounts = all_accounts[:args.limit]
    elif args.all:
        accounts = all_accounts
    else:
        # Default: Top 5 accounts for fast verification
        print("No filter specified. Defaulting to top 5 seed accounts for fast verification.")
        print("(Use --all to run all accounts, --limit <N>, or --site <name>)")
        accounts = all_accounts[:5]

    print(f"\n🚀 Launching Forensic Benchmark across {len(accounts)} seed platforms (concurrency={args.concurrency})...\n")

    results = []
    sem = asyncio.Semaphore(args.concurrency)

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

        async def worker(acc):
            async with sem:
                res = await evaluate_single_site(browser, acc)
                results.append(res)

        tasks = [worker(acc) for acc in accounts]
        await asyncio.gather(*tasks)
        await browser.close()

    # Sort results by row_id
    results.sort(key=lambda x: x["row_id"])

    # Output CLI table
    print_cli_summary_table(results)

    # Output JSON & HTML reports
    json_path = os.path.join(OUTPUT_DIR, "benchmark_report_latest.json")
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    html_path = os.path.join(OUTPUT_DIR, "benchmark_report_latest.html")
    render_html_report(results, html_path)

    print(f"📄 Full JSON Results: {json_path}")
    print(f"🌐 Interactive HTML Scorecard: {html_path}\n")


if __name__ == "__main__":
    asyncio.run(main())
