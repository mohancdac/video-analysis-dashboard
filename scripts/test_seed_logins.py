import asyncio
import csv
import json
import logging
import os
import re
import sys
from datetime import datetime
from urllib.parse import urlparse
from playwright.async_api import async_playwright
from playwright_stealth import Stealth

# Add project root to sys.path
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from crawler import (
    phase_1_authentication,
    normalize_url_for_login,
    bypass_splash_screen,
    close_popups,
    wait_for_rendering
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

OUTPUT_DIR = os.path.join(BASE_DIR, "outputs", "seed_test_results")
SCREENSHOT_DIR = os.path.join(OUTPUT_DIR, "screenshots")
os.makedirs(SCREENSHOT_DIR, exist_ok=True)

def get_valid(val):
    return str(val).strip() if val and str(val).strip().upper() not in ["N/A", "NONE", ""] else None

def load_seed_accounts():
    csv_path = os.path.join(BASE_DIR, "rules", "seed_accounts.csv")
    accounts = []
    with open(csv_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for idx, row in enumerate(reader, start=2): # line number in csv
            url = (row.get("Url") or "").strip()
            name = (row.get("Name") or "").strip()
            pwd = get_valid(row.get("Password"))
            user = get_valid(row.get("Username"))
            mobile = get_valid(row.get("Mobile Number"))
            email = get_valid(row.get("E-mail ID"))
            otp = str(row.get("OTP (Y/N)", "")).strip().lower() in ["yes", "y", "true"]
            captcha = str(row.get("Captcha (Y/N)", "")).strip().lower() in ["yes", "y", "true"]

            accounts.append({
                "row_id": idx,
                "name": name,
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

async def test_single_account(browser, account, timeout_sec=25):
    row_id = account["row_id"]
    name = account["name"] or urlparse(account["url"]).netloc
    url = account["url"]
    
    if not url:
        return {**account, "status": "SKIPPED_NO_URL", "detail": "Empty URL"}
    if not account["password"]:
        return {**account, "status": "SKIPPED_NO_PASSWORD", "detail": "Password is N/A or empty"}

    norm_url = normalize_url_for_login(url)
    logging.info(f"[{row_id}] Testing '{name}' -> {norm_url} (ID: {account['username']})")

    context = await browser.new_context(
        viewport={"width": 1280, "height": 800},
        has_touch=True,
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
    page = await context.new_page()
    await Stealth().apply_stealth_async(page)

    result = {
        **account,
        "status": "UNKNOWN",
        "detail": "",
        "screenshot": None,
        "error": None
    }

    otp_prompt_detected = False
    async def otp_probe_callback():
        nonlocal otp_prompt_detected
        otp_prompt_detected = True
        logging.info(f"[{row_id}] OTP Prompt Callback Triggered!")
        return None

    try:
        # 1. Navigation
        try:
            await page.goto(norm_url, wait_until="domcontentloaded", timeout=12000)
            await page.wait_for_timeout(1500)
        except Exception as e:
            # Try commit navigation fallback
            try:
                await page.goto(norm_url, wait_until="commit", timeout=8000)
                await page.wait_for_timeout(2000)
            except Exception as e2:
                result["status"] = "NETWORK_UNREACHABLE"
                result["detail"] = str(e2).splitlines()[0]
                return result

        await wait_for_rendering(page, timeout_ms=4000)
        await bypass_splash_screen(page, wait_timeout=2.0)
        await close_popups(page)

        # 2. Authenticate
        auth_success = await phase_1_authentication(
            page,
            account,
            otp_callback=otp_probe_callback
        )

        # 3. Analyze Post-Submission Page State
        await page.wait_for_timeout(2000)
        
        # Check for OTP prompt
        has_otp_input = await page.locator('input[placeholder*="otp" i], input[placeholder*="verification" i], .van-password-input, .otp-input').count() > 0
        if otp_prompt_detected or (has_otp_input and account["otp_required"]):
            result["status"] = "OTP_REQUIRED"
            result["detail"] = "Credentials accepted; site prompted for 2FA / OTP verification"
        else:
            # Check for post-login indicators
            post_login = page.locator("a, button, span, div").filter(
                has_text=re.compile(r"^\s*(deposit|wallet|recharge|balance|bal\s*:|withdraw|profile|logout|my account)\s*$", re.IGNORECASE)
            )
            count = await post_login.count()
            found_indicator = None
            for i in range(count):
                if await post_login.nth(i).is_visible():
                    found_indicator = (await post_login.nth(i).inner_text()).strip()
                    break

            # Also check for username display
            uid = (account["account_id"] or account["username"] or "").lower()
            page_text = (await page.content()).lower()

            if found_indicator:
                result["status"] = "SUCCESS"
                result["detail"] = f"Logged in! Detected indicator: '{found_indicator}'"
            elif uid and len(uid) > 4 and uid in page_text:
                result["status"] = "SUCCESS"
                result["detail"] = f"Logged in! Username '{uid}' detected on dashboard"
            else:
                # Check for explicit error messages across all alerts and toasts
                err_text = await page.evaluate("""() => {
                    const errEls = Array.from(document.querySelectorAll('.van-toast, .error, .alert, [class*="error"], [class*="toast"], .ant-message, [role="alert"], .el-message'));
                    for (const el of errEls) {
                        const t = (el.innerText || '').trim();
                        if (!t) continue;
                        if (['wrong', 'incorrect', 'not exist', 'does not exist', 'error: 147', 'error', 'failed', 'invalid', 'password'].some(k => t.toLowerCase().includes(k))) {
                            return t;
                        }
                    }
                    for (const el of errEls) {
                        const t = (el.innerText || '').trim();
                        if (t && !t.toLowerCase().includes('permission')) return t;
                    }
                    return null;
                }""")
                if err_text:
                    if any(kw in err_text.lower() for kw in ["wrong", "incorrect", "not exist", "does not exist", "error: 147", "password", "invalid"]):
                        result["status"] = "BAD_CREDENTIALS"
                        result["detail"] = f"Site rejected credentials: '{err_text}'"
                    else:
                        result["status"] = "LOGIN_FAILED"
                        result["detail"] = f"Site returned: '{err_text}'"
                elif auth_success:
                    # Check if URL redirected to home/main/lobby
                    curr_url = page.url.lower()
                    if any(h in curr_url for h in ['#/home', '#/main', '#/index', '/lobby', '/dashboard']) or (norm_url.endswith('/login') and not curr_url.endswith('/login')):
                        result["status"] = "SUCCESS"
                        result["detail"] = f"Logged in! Redirected to: {curr_url}"
                    else:
                        result["status"] = "SUBMITTED_AMBIGUOUS"
                        result["detail"] = "Form submitted successfully; awaiting post-login state"
                else:
                    result["status"] = "LOGIN_FAILED"
                    result["detail"] = "Could not locate login trigger or submit form"

        # Screenshot proof
        safe_name = re.sub(r'[^a-zA-Z0-9_]', '_', name or f"site_{row_id}")[:30]
        ss_path = os.path.join(SCREENSHOT_DIR, f"{row_id}_{safe_name}.jpg")
        await page.screenshot(path=ss_path, quality=60, type="jpeg")
        result["screenshot"] = ss_path

    except Exception as ex:
        result["status"] = "EXCEPTION"
        result["error"] = str(ex).splitlines()[0]
        result["detail"] = f"Error during test: {result['error']}"
    finally:
        await context.close()

    logging.info(f"[{row_id}] Result for '{name}': {result['status']} -> {result['detail']}")
    return result

async def run_batch(accounts, concurrency=4):
    results = []
    sem = asyncio.Semaphore(concurrency)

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
                res = await test_single_account(browser, acc)
                results.append(res)
                # Save partial results incrementally
                with open(os.path.join(OUTPUT_DIR, "login_test_report_partial.json"), "w") as f:
                    json.dump(results, f, indent=2)

        tasks = [worker(acc) for acc in accounts]
        await asyncio.gather(*tasks)
        await browser.close()

    return results

def print_summary_table(results):
    from collections import Counter
    counts = Counter([r["status"] for r in results])
    print("\n=======================================================")
    print("           SEED ACCOUNT LOGIN TEST REPORT              ")
    print("=======================================================")
    print(f"Total Accounts Tested: {len(results)}")
    for status, count in counts.most_common():
        pct = (count / len(results)) * 100
        print(f"  {status:<25}: {count:>3} ({pct:>5.1f}%)")
    print("=======================================================\n")

if __name__ == "__main__":
    accounts = load_seed_accounts()
    # Support testing a subset via command line (e.g. limit=5 or range)
    limit = int(sys.argv[1]) if len(sys.argv) > 1 else len(accounts)
    subset = accounts[:limit]
    print(f"Starting test for {len(subset)} seed accounts with concurrency=4...")
    all_results = asyncio.run(run_batch(subset, concurrency=4))
    
    # Save final report
    final_report_path = os.path.join(OUTPUT_DIR, "login_test_report.json")
    with open(final_report_path, "w") as f:
        json.dump(all_results, f, indent=2)
    print(f"Final results saved to {final_report_path}")
    print_summary_table(all_results)
