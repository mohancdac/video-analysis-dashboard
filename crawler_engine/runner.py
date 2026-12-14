import os
import json
import logging
import asyncio
from urllib.parse import urlparse
from playwright.async_api import async_playwright, Page
from playwright_stealth import Stealth

from crawler_engine.credentials import normalize_url_for_login, get_seed_credentials
from crawler_engine.solvers import (
    wait_for_rendering,
    bypass_splash_screen,
    solve_cloudflare_turnstile,
    close_popups,
    dismiss_role_dialogs,
    dismiss_cookie_and_consent_banners
)
from crawler_engine.apk_hunter import harvest_and_dismiss_popups, phase_homepage_apk_hunt
from crawler_engine.legal_harvester import perform_smooth_footer_journey, harvest_footer_legal_intelligence
from crawler_engine.social_harvester import harvest_social_channels, merge_social_intelligence
from crawler_engine.auth import phase_1_authentication
from crawler_engine.cashier import (
    phase_2_context_exploration,
    phase_3_affiliate_profile,
    phase_4_financial_execution,
    parse_payment_payload_for_record
)

async def harvest_dom_navigation(page: Page) -> dict:
    """
    DOM Navigation & Journey Harvester:
    Extracts structured site navigation (header tabs, lobby categories, bottom nav, game cards).
    """
    try:
        return await page.evaluate(r"""() => {
            const headerLinks = [];
            document.querySelectorAll('header a, nav a, .header a, .nav a, [role="navigation"] a, [class*="navbar"] a, [class*="nav-item"]').forEach(el => {
                const text = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
                const href = el.getAttribute('href') || el.getAttribute('data-href') || '';
                if (text && text.length > 1 && text.length < 50 && !headerLinks.some(l => l.text === text)) {
                    headerLinks.push({ text, href });
                }
            });

            const lobbyCategories = [];
            const catSelectors = [
                '.game-type', '.category-tab', '.tab-item', '[class*="tab-item"]',
                '[class*="category"]', '[class*="nav-tab"]', '[class*="game-tab"]',
                '.van-tab', '.ant-tabs-tab', '[role="tab"]', '.category-list li',
                '.game-nav a', '.games-nav span', '.lobby-nav a', '.nav-pills a'
            ];
            document.querySelectorAll(catSelectors.join(', ')).forEach(el => {
                const text = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
                if (text && text.length > 1 && text.length < 35 && !text.includes('\n') && !lobbyCategories.includes(text)) {
                    lobbyCategories.push(text);
                }
            });

            const bottomNav = [];
            const bottomSelectors = [
                '.van-tabbar-item', '[class*="tabbar"]', '.bottom-nav a',
                '.footer-menu a', '.bottom-menu a', '[class*="bottom-nav"]'
            ];
            document.querySelectorAll(bottomSelectors.join(', ')).forEach(el => {
                const text = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
                if (text && text.length > 1 && text.length < 30 && !bottomNav.includes(text)) {
                    bottomNav.push(text);
                }
            });

            const gameTitles = [];
            document.querySelectorAll('[class*="game-name"], [class*="game-title"], [class*="game_name"], .game-item p, .game-box span').forEach(el => {
                const text = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ');
                if (text && text.length > 2 && text.length < 40 && !gameTitles.includes(text)) {
                    gameTitles.push(text);
                }
            });

            return {
                header_nav: headerLinks.slice(0, 20),
                lobby_categories: lobbyCategories.slice(0, 25),
                bottom_nav: bottomNav.slice(0, 10),
                sample_game_titles: gameTitles.slice(0, 25)
            };
        }""")
    except Exception as e:
        logging.debug(f"harvest_dom_navigation error: {e}")
        return {"header_nav": [], "lobby_categories": [], "bottom_nav": [], "sample_game_titles": []}


def merge_navigation_intel(existing: dict, new_data: dict) -> dict:
    if not existing:
        existing = {"header_nav": [], "lobby_categories": [], "bottom_nav": [], "sample_game_titles": []}
    for key in ["lobby_categories", "bottom_nav", "sample_game_titles"]:
        combined = list(dict.fromkeys(existing.get(key, []) + new_data.get(key, [])))
        existing[key] = combined
    seen_texts = {item.get("text") for item in existing.get("header_nav", [])}
    for item in new_data.get("header_nav", []):
        t = item.get("text")
        if t and t not in seen_texts:
            existing.setdefault("header_nav", []).append(item)
            seen_texts.add(t)
    return existing


def log_journey_step(forensic_store: dict, stage: str, label: str, details: dict = None):
    try:
        from datetime import datetime
        store = forensic_store.setdefault("recorded_journey", [])
        store.append({
            "stage": stage,
            "label": label,
            "timestamp": datetime.now().isoformat(),
            "details": details or {}
        })
    except Exception:
        pass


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
        "omniparser_fallbacks": [],
        "slider_solved": False,
        "site_navigation": {
            "header_nav": [],
            "lobby_categories": [],
            "bottom_nav": [],
            "sample_game_titles": []
        },
        "recorded_journey": []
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

        # === similarity-collector (added) : START ===
        _collector = None
        if os.environ.get("COLLECTOR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on"):
            from crawler_engine.collector import attach as _collector_attach
            _collector = await _collector_attach(context, task_id=task_id)
        # === similarity-collector (added) : END ===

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

                                net_eps = forensic_store.setdefault("network_endpoints", [])
                                if not any(ep.get("endpoint_url") == response.url and ep.get("method") == response.request.method for ep in net_eps):
                                    ep_record = parse_payment_payload_for_record(
                                        json_data,
                                        response.url,
                                        method=response.request.method,
                                        status=response.status,
                                        phase="Gateway Telemetry",
                                        action="Background Payment API Call"
                                    )
                                    net_eps.append(ep_record)
                                    if ep_record.get("payee_vpa"):
                                        vpas = forensic_store.setdefault("captured_vpas", [])
                                        if ep_record["payee_vpa"] not in vpas:
                                            vpas.append(ep_record["payee_vpa"])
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

        logging.info(f"Navigating to {normalized_url}...")
        nav_success = False
        for attempt in range(2):
            try:
                await page.goto(normalized_url, wait_until="domcontentloaded", timeout=25000)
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
                await page.goto(normalized_url, wait_until="commit", timeout=25000)
                await page.wait_for_timeout(2000)
            except Exception as e:
                logging.error(f"Commit navigation fallback failed: {e}")

        rendered = await wait_for_rendering(page, timeout_ms=8000)
        await solve_cloudflare_turnstile(page)
        await dismiss_cookie_and_consent_banners(page)

        # Blank page recovery (handles hung affiliate redirects / protocol errors like refpa3665.com)
        if not rendered:
            try:
                body_len = await page.evaluate("() => document.body ? (document.body.innerText || '').trim().length : 0")
                if body_len < 5:
                    logging.warning(f"🚨 Page rendered empty DOM on {normalized_url}. Probing fallback navigation...")
                    await page.goto(normalized_url, wait_until="load", timeout=12000)
                    await page.wait_for_timeout(2000)
                    rendered = await wait_for_rendering(page, timeout_ms=5000)
                    if not rendered and await page.evaluate("() => document.body ? (document.body.innerText || '').trim().length : 0") < 5:
                        forensic_store["crawler_error"] = f"Target host '{clean_domain}' rendered a blank canvas. Upstream HTTP handshake or CDN geo-restriction prevented client rendering."
                        logging.warning(f"Target host '{clean_domain}' failed client rendering.")
            except Exception as bp_err:
                logging.debug(f"Blank page recovery note: {bp_err}")

        await bypass_splash_screen(page, wait_timeout=3.0)
        await dismiss_cookie_and_consent_banners(page)
        await harvest_and_dismiss_popups(page, forensic_store, clean_domain)

        log_journey_step(forensic_store, "ENTRY_LANDING", f"Navigated to landing URL '{page.url}'", {"url": page.url})
        try:
            pre_nav = await harvest_dom_navigation(page)
            forensic_store["site_navigation"] = merge_navigation_intel(forensic_store.get("site_navigation", {}), pre_nav)
        except Exception:
            pass

        # STAGE 1: Pre-Login Social & Support Footprint (Public)
        try:
            pre_social = await harvest_social_channels(page, stage="pre_login")
            forensic_store["social_intelligence"] = merge_social_intelligence(
                forensic_store.get("social_intelligence", {}), pre_social
            )
        except Exception as s_err:
            logging.debug(f"Pre-login social harvesting notice: {s_err}")

        creds = get_seed_credentials(url, current_page_url=page.url)

        active_lobby_url = normalized_url
        if creds:
            logging.info(f"Found Seed Credentials for {creds.get('name', url)}. ID: {creds['username']}, Captcha: {creds['captcha_required']}, OTP: {creds['otp_required']}")
            auth_success = await phase_1_authentication(page, creds, otp_callback, state_callback, forensic_store=forensic_store)
            log_journey_step(forensic_store, "AUTH_ONBOARDING", f"Authentication {'succeeded' if auth_success else 'failed/bypassed'}", {
                "auth_success": bool(auth_success),
                "post_auth_url": page.url,
                "redirected_domain": forensic_store.get("redirected_exchange_domain")
            })
            try:
                post_auth_nav = await harvest_dom_navigation(page)
                forensic_store["site_navigation"] = merge_navigation_intel(forensic_store.get("site_navigation", {}), post_auth_nav)
            except Exception:
                pass
            if not auth_success:
                logging.warning("Auth completed with warnings. Proceeding with exploration.")
            else:
                post_auth_url = page.url
                if post_auth_url and post_auth_url != "about:blank" and "login" not in post_auth_url.lower() and not any(p in post_auth_url.lower() for p in ["/wallet", "/deposit", "/cashier"]):
                    active_lobby_url = post_auth_url
                    logging.info(f"Updated active session lobby URL: {active_lobby_url}")
                    post_auth_domain = urlparse(post_auth_url).netloc.replace("www.", "").lower()
                    if post_auth_domain and post_auth_domain != clean_domain:
                        logging.info(f"🚨 Detected post-login domain switch: {clean_domain} -> {post_auth_domain}")
                        forensic_store["redirected_exchange_domain"] = post_auth_domain
                        forensic_store["domain_transition"] = {
                            "initial_domain": clean_domain,
                            "redirected_domain": post_auth_domain,
                            "entry_url": normalized_url,
                            "post_auth_url": post_auth_url,
                            "transition_detected": True,
                            "technical_observation": f"Post-login cross-domain redirection detected: User entered via marketing front-door '{clean_domain}', and session transitioned to live backend exchange engine '{post_auth_domain}'."
                        }
        else:
            logging.warning(f"No matching credentials found for {url}. Proceeding unauthenticated.")
            log_journey_step(forensic_store, "AUTH_ONBOARDING", "Unauthenticated guest exploration (no seed credentials)")

        await bypass_splash_screen(page, wait_timeout=2.0)
        await dismiss_cookie_and_consent_banners(page)
        await harvest_and_dismiss_popups(page, forensic_store, clean_domain)

        # =========================================================================
        # PHASE 2: IMMEDIATE FINANCIAL EXECUTION (DEPOSIT & CASHIER)
        # Prioritized immediately after login while session is fresh and Deposit is in view
        # =========================================================================
        logging.info("Executing Phase 4 Financial Execution immediately post-login...")
        await phase_4_financial_execution(page, state_callback, creds=creds, otp_callback=otp_callback, forensic_store=forensic_store)
        log_journey_step(forensic_store, "FINANCIAL_CASHIER", "Executed 4-Hub Cashier navigation & payment audit", {
            "channels_found": len(forensic_store.get("deposit_channels", [])),
            "payment_apis_found": len(forensic_store.get("payment_apis", []))
        })

        # =========================================================================
        # RECOVERY / RETURN-TO-LOBBY HANDSHAKE
        # Ensure deposit modals are dismissed or page returns to main lobby for game traversal
        # =========================================================================
        async def recover_if_stranded_or_404():
            try:
                await dismiss_cookie_and_consent_banners(page)
                await close_popups(page)
                await dismiss_role_dialogs(page)
                cur_url = page.url
                is_404 = "404" in cur_url or "404" in (await page.title()).lower()
                if not is_404:
                    is_404 = await page.evaluate("() => (/404/i.test(document.body.innerText) && /(oops|not\\s*found|sorry|error)/i.test(document.body.innerText))")

                # Blank canvas / empty DOM detection (prevents white screen from unauthenticated SPA shells like polymarket.com/profile)
                is_blank = False
                try:
                    body_len = await page.evaluate("() => document.body ? (document.body.innerText || '').trim().length : 0")
                    is_blank = (body_len < 10)
                except Exception:
                    is_blank = False

                should_recover = (
                    is_404
                    or is_blank
                    or cur_url == "about:blank"
                    or any(p in cur_url.lower() for p in ["/wallet", "/recharge", "/deposit", "/cashier", "/pay", "/order", "/profile"])
                    or cur_url.endswith("/app")
                )

                if should_recover and cur_url != active_lobby_url:
                    logging.info(f"Returning from cashier/blank/stranded view ({cur_url}, blank={is_blank}) back to active lobby ({active_lobby_url})...")
                    await page.goto(active_lobby_url, wait_until="commit", timeout=10000)
                    await page.wait_for_timeout(2000)
                    await bypass_splash_screen(page, wait_timeout=2.0)
                    await harvest_and_dismiss_popups(page, forensic_store, clean_domain)
            except Exception as ret_err:
                logging.debug(f"Lobby recovery notice: {ret_err}")

        await recover_if_stranded_or_404()

        # =========================================================================
        # STAGE 2: POST-LOGIN VIP SOCIAL & SUPPORT FOOTPRINT
        # =========================================================================
        try:
            post_social = await harvest_social_channels(page, stage="post_login")
            forensic_store["social_intelligence"] = merge_social_intelligence(
                forensic_store.get("social_intelligence", {}), post_social
            )
        except Exception as s_err2:
            logging.debug(f"Post-login social harvesting notice: {s_err2}")

        # =========================================================================
        # PHASE 3: BETTING & CASINO PLATFORM TRAVERSAL (SPORTSBOOK & CASINO LOBBIES)
        # =========================================================================
        await phase_2_context_exploration(page, state_callback, creds=creds, otp_callback=otp_callback)
        try:
            post_context_nav = await harvest_dom_navigation(page)
            forensic_store["site_navigation"] = merge_navigation_intel(forensic_store.get("site_navigation", {}), post_context_nav)
            nav_now = forensic_store.get("site_navigation", {})
            if not nav_now.get("lobby_categories") and not nav_now.get("sample_game_titles"):
                try:
                    from crawler_engine.omniparser_fallback import omniparser_extract_lobby_labels
                    omni_nav = await omniparser_extract_lobby_labels(page, forensic_store=forensic_store)
                    if omni_nav.get("lobby_categories") or omni_nav.get("sample_game_titles"):
                        forensic_store["site_navigation"] = merge_navigation_intel(nav_now, omni_nav)
                except Exception as omni_nav_err:
                    logging.debug(f"OmniParser lobby extraction notice: {omni_nav_err}")
            log_journey_step(forensic_store, "LOBBY_EXPLORATION", "Explored gaming categories and lobby felt", {
                "lobby_categories": forensic_store.get("site_navigation", {}).get("lobby_categories", [])[:10],
                "bottom_nav": forensic_store.get("site_navigation", {}).get("bottom_nav", [])[:5]
            })
        except Exception:
            pass

        await recover_if_stranded_or_404()
        await phase_3_affiliate_profile(page, state_callback, creds=creds, otp_callback=otp_callback)
        await recover_if_stranded_or_404()

        # =========================================================================
        # PHASE 4: HOMEPAGE APK HUNT & FOOTER LEGAL HARVESTING
        # =========================================================================
        if state_callback:
            state_callback("current_phase", "homepage_apk")
        await phase_homepage_apk_hunt(page, forensic_store, page.url, clean_domain)
        log_journey_step(forensic_store, "APP_DISTRIBUTION", "Swept navbar and modal dialogs for Android APK packages", {
            "apks_harvested": len(forensic_store.get("apks", []))
        })

        if state_callback:
            state_callback("current_phase", "footer_legal")
        await perform_smooth_footer_journey(page)
        await harvest_footer_legal_intelligence(page, page.url, clean_domain, forensic_store)
        log_journey_step(forensic_store, "FOOTER_LEGAL", "Completed smooth footer journey and harvested corporate licensing", {
            "footer_links": len(forensic_store.get("legal_intelligence", {}).get("footer_links", []))
        })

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
            await _collector.finish(extra=forensic_store)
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
