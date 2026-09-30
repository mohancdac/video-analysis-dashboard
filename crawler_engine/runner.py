import os
import json
import logging
import asyncio
from urllib.parse import urlparse
from playwright.async_api import async_playwright, Page
from playwright_stealth import Stealth

from crawler_engine.credentials import normalize_url_for_login, get_seed_credentials
from crawler_engine.solvers import wait_for_rendering, bypass_splash_screen, solve_cloudflare_turnstile
from crawler_engine.apk_hunter import harvest_and_dismiss_popups, phase_homepage_apk_hunt
from crawler_engine.legal_harvester import perform_smooth_footer_journey, harvest_footer_legal_intelligence
from crawler_engine.social_harvester import harvest_social_channels, merge_social_intelligence
from crawler_engine.auth import phase_1_authentication
from crawler_engine.cashier import (
    phase_2_context_exploration,
    phase_3_affiliate_profile,
    phase_4_financial_execution
)

async def crawl_and_record(
    url: str,
    duration: int = 60,
    output_dir: str = "temp_videos",
    task_id: int = None,
    otp_callback=None,
    state_callback=None
) -> str:
    """
    Executes the Complete Multi-Phase Forensic Crawl Pipeline.
    """
    if not os.path.exists(output_dir):
        os.makedirs(output_dir)

    if state_callback:
        state_callback("current_phase", "init")

    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"

    clean_domain = urlparse(url).netloc.replace("www.", "").lower() or f"site_{task_id or 'unknown'}"
    forensic_store = {
        "task_id": task_id,
        "url": url,
        "domain": clean_domain,
        "apks": [],
        "legal_intelligence": {},
        "payment_apis": [],
        "deposit_channels": [],
        "slider_solved": False
    }

    normalized_url = normalize_url_for_login(url)
    if normalized_url != url:
        logging.info(f"Normalized register URL '{url}' -> '{normalized_url}'")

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
        context = await browser.new_context(
            record_video_dir=output_dir,
            record_video_size={"width": 1920, "height": 1080},
            viewport={"width": 1920, "height": 1080},
            has_touch=True,
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
        )

        page = await context.new_page()

        page.on("dialog", lambda dialog: asyncio.create_task(dialog.dismiss()))

        async def handle_payment_response(response):
            try:
                resp_url = response.url.lower()
                if any(kw in resp_url for kw in ["pay", "order", "deposit", "gateway", "cashier", "upi", "checkout", "recharge", "crypto", "wallet"]):
                    ct = response.headers.get("content-type", "").lower()
                    if "application/json" in ct or "text/json" in ct:
                        json_data = await response.json()
                        if isinstance(json_data, dict):
                            keys_str = " ".join(str(k) for k in json_data.keys()).lower()
                            vals_str = json.dumps(json_data).lower()
                            if any(k in keys_str + vals_str for k in [
                                "vpa", "upi", "order", "amount", "merchant", "qrcode", "pay_url", "url", "qr",
                                "trc20", "bep20", "usdt", "wallet", "ifsc", "account", "bank"
                            ]):
                                api_record = {
                                    "url": response.url,
                                    "status": response.status,
                                    "method": response.request.method,
                                    "data": json_data
                                }
                                if api_record not in forensic_store["payment_apis"]:
                                    forensic_store["payment_apis"].append(api_record)
                                    logging.info(f"✔ Intercepted payment gateway API payload from: {response.url}")
            except Exception:
                pass

        page.on("response", handle_payment_response)

        async def handle_new_tab(new_p: Page):
            try:
                logging.info(f"🚨 New tab/popup spawned: {new_p.url}. Binding payment gateway observer & bringing to front...")
                await Stealth().apply_stealth_async(new_p)
                new_p.on("response", handle_payment_response)
                await new_p.wait_for_timeout(1000)
                await new_p.bring_to_front()
            except Exception as tab_err:
                logging.debug(f"New tab bring_to_front warning: {tab_err}")

        def on_new_tab(new_p: Page):
            asyncio.create_task(handle_new_tab(new_p))

        context.on("page", on_new_tab)

        await Stealth().apply_stealth_async(page)

        # === similarity-collector (added) : START ===
        _collector = None
        if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
            from crawler_engine.collector import attach as _collector_attach
            _collector = await _collector_attach(page, context, task_id, clean_domain, url)
        # === similarity-collector (added) : END ===

        logging.info(f"Navigating to {normalized_url}...")
        nav_success = False
        for attempt in range(2):
            try:
                await page.goto(normalized_url, wait_until="domcontentloaded", timeout=15000)
                await page.wait_for_timeout(1500)
                cur_url = page.url
                if cur_url and cur_url != "about:blank":
                    nav_success = True
                    break
                else:
                    logging.warning(f"Attempt {attempt + 1}: Page remained at about:blank. Retrying...")
            except Exception as e:
                logging.warning(f"Attempt {attempt + 1} navigation error: {e}")
                await page.wait_for_timeout(1000)

        if not nav_success or page.url == "about:blank":
            try:
                logging.info("Forcing commit navigation fallback to avoid blank video...")
                await page.goto(normalized_url, wait_until="commit", timeout=15000)
                await page.wait_for_timeout(2000)
            except Exception as e:
                logging.error(f"Commit navigation fallback failed: {e}")

        await wait_for_rendering(page, timeout_ms=8000)
        await solve_cloudflare_turnstile(page)

        await bypass_splash_screen(page, wait_timeout=3.0)
        await harvest_and_dismiss_popups(page, forensic_store, clean_domain)

        # STAGE 1: Pre-Login Social & Support Footprint (Public)
        try:
            pre_social = await harvest_social_channels(page, stage="pre_login")
            forensic_store["social_intelligence"] = merge_social_intelligence(
                forensic_store.get("social_intelligence", {}), pre_social
            )
        except Exception as s_err:
            logging.debug(f"Pre-login social harvesting notice: {s_err}")

        creds = get_seed_credentials(url, current_page_url=page.url)

        if creds:
            logging.info(f"Found Seed Credentials for {creds.get('name', url)}. ID: {creds['username']}, Captcha: {creds['captcha_required']}, OTP: {creds['otp_required']}")
            auth_success = await phase_1_authentication(page, creds, otp_callback, state_callback, forensic_store=forensic_store)
            if not auth_success:
                logging.warning("Auth completed with warnings. Proceeding with exploration.")
        else:
            logging.warning(f"No matching credentials found for {url}. Proceeding unauthenticated.")

        await bypass_splash_screen(page, wait_timeout=2.0)
        await harvest_and_dismiss_popups(page, forensic_store, clean_domain)

        if state_callback:
            state_callback("current_phase", "homepage_apk")
        await phase_homepage_apk_hunt(page, forensic_store, page.url, clean_domain)

        if state_callback:
            state_callback("current_phase", "footer_legal")
        await perform_smooth_footer_journey(page)
        await harvest_footer_legal_intelligence(page, page.url, clean_domain, forensic_store)

        await phase_2_context_exploration(page, state_callback, creds=creds, otp_callback=otp_callback)
        await phase_3_affiliate_profile(page, state_callback, creds=creds, otp_callback=otp_callback)

        # STAGE 2: Post-Login Social & Support Footprint (VIP / Member Drawers)
        try:
            post_social = await harvest_social_channels(page, stage="post_login")
            forensic_store["social_intelligence"] = merge_social_intelligence(
                forensic_store.get("social_intelligence", {}), post_social
            )
        except Exception as s_err2:
            logging.debug(f"Post-login social harvesting notice: {s_err2}")

        await phase_4_financial_execution(page, state_callback, creds=creds, otp_callback=otp_callback, forensic_store=forensic_store)

        if state_callback:
            state_callback("current_phase", "finalizing")

        try:
            if task_id:
                task_dir = os.path.join("outputs", str(task_id))
                os.makedirs(task_dir, exist_ok=True)
                with open(os.path.join(task_dir, "crawler_forensics.json"), "w") as f:
                    json.dump(forensic_store, f, indent=2, default=str)
            os.makedirs("outputs", exist_ok=True)
            with open(os.path.join("outputs", f"crawler_forensics_{clean_domain}.json"), "w") as f:
                json.dump(forensic_store, f, indent=2, default=str)
            if state_callback:
                state_callback("crawler_forensics", forensic_store)
        except Exception as e:
            logging.warning(f"Failed to persist crawler forensics: {e}")

        # === similarity-collector (added) : START ===
        if _collector:
            await _collector.finish(forensic_store)
        # === similarity-collector (added) : END ===

        logging.info("Crawler finished all phases. Flushing video buffer (2s)...")
        for i in range(2):
            if state_callback:
                state_callback("progress", 0.8 + (i / 2.0) * 0.2)
            await page.wait_for_timeout(1000)

        if state_callback:
            state_callback("progress", 1.0)

        await page.close()
        video_path = await page.video.path()
        await context.close()
        await browser.close()

        logging.info(f"Crawl complete. Evidence video saved to: {video_path}")
        return video_path
