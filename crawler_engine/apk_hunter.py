import os
import re
import time
import asyncio
import logging
import hashlib
from datetime import datetime
from urllib.parse import urlparse, urljoin
import cv2
from playwright.async_api import Page
from crawler_engine.solvers import dismiss_role_dialogs, close_popups, dismiss_cookie_and_consent_banners

def _download_apk_worker(apk_url: str, output_path: str, max_size_bytes: int = 100 * 1024 * 1024, timeout: int = 45) -> dict:
    """Synchronous streaming worker run inside asyncio.to_thread."""
    try:
        import requests
        headers = {
            "User-Agent": "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
        }
        sha256 = hashlib.sha256()
        md5 = hashlib.md5()
        downloaded = 0

        with requests.get(apk_url, headers=headers, stream=True, timeout=timeout) as resp:
            resp.raise_for_status()
            with open(output_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if chunk:
                        f.write(chunk)
                        sha256.update(chunk)
                        md5.update(chunk)
                        downloaded += len(chunk)
                        if downloaded > max_size_bytes:
                            logging.warning(f"APK download exceeded max limit ({max_size_bytes} bytes). Aborting.")
                            break

        return {
            "success": True,
            "path": output_path,
            "size_bytes": downloaded,
            "size_mb": round(downloaded / (1024 * 1024), 2),
            "sha256": sha256.hexdigest(),
            "md5": md5.hexdigest(),
            "url": apk_url
        }
    except Exception as e:
        logging.warning(f"Background APK download failed for {apk_url}: {e}")
        if os.path.exists(output_path):
            try:
                os.remove(output_path)
            except Exception:
                pass
        return {"success": False, "error": str(e), "url": apk_url}


async def download_apk_in_background(apk_url: str, base_url: str, domain: str, source: str, forensic_store: dict = None):
    """Detached background task to download and hash an APK file without blocking the browser crawl."""
    try:
        if not isinstance(forensic_store, dict):
            forensic_store = {}
        if not apk_url or not isinstance(apk_url, str):
            return
        clean_url = apk_url.strip()
        if not clean_url or clean_url.startswith("javascript:") or clean_url.startswith("#"):
            return
        full_url = urljoin(base_url, clean_url)
        existing_urls = [a.get("url") for a in forensic_store.get("apks", [])]
        if full_url in existing_urls:
            return

        apk_dir = os.path.join("outputs", "apks", domain)
        os.makedirs(apk_dir, exist_ok=True)

        parsed_path = urlparse(full_url).path
        base_name = os.path.basename(parsed_path) or f"app_{int(time.time())}.apk"
        if not base_name.endswith(".apk"):
            base_name += ".apk"
        safe_name = re.sub(r"[^a-zA-Z0-9_\.-]", "_", base_name)
        timestamp = int(time.time())
        target_path = os.path.join(apk_dir, f"{timestamp}_{safe_name}")

        logging.info(f"Queuing detached background APK download from: {full_url} -> {target_path}")
        result = await asyncio.to_thread(_download_apk_worker, full_url, target_path)
        if result.get("success"):
            apk_record = {
                "discovered": True,
                "source": source,
                "url": full_url,
                "webpage_url": base_url,
                "local_path": target_path,
                "filename": os.path.basename(target_path),
                "sha256": result["sha256"],
                "md5": result["md5"],
                "size_mb": result["size_mb"],
                "size_bytes": result["size_bytes"],
                "timestamp": datetime.now().isoformat()
            }
            forensic_store.setdefault("apks", []).append(apk_record)
            if not forensic_store.get("apk_evidence"):
                forensic_store["apk_evidence"] = apk_record
            logging.info(f"✔ Successfully harvested APK ({result['size_mb']} MB, SHA256: {result['sha256'][:12]}...)")
    except Exception as e:
        logging.warning(f"Error in download_apk_in_background: {e}")


async def inspect_and_harvest_dialog_apks(page: Page, forensic_store: dict = None, base_url: str = "", domain: str = ""):
    """Scans visible modal dialogs for APK download links before closing them."""
    if forensic_store is None:
        return
    try:
        current_base = base_url or page.url
        current_dom = domain or urlparse(current_base).netloc.replace("www.", "").lower()
        apk_links = await page.evaluate("""() => {
            const found = [];
            const dialogs = document.querySelectorAll(
                '[role="dialog"], [aria-modal="true"], .van-dialog, .van-popup, .modal, .ant-modal, [class*="dialog"], [class*="modal"], [class*="z-[999]"], [class*="z-[5000]"], div.fixed.inset-0:not([class*="pointer-events-none"])'
            );
            for (const d of dialogs) {
                const r = d.getBoundingClientRect();
                if (r.width < 5 || r.height < 5) continue;
                const els = d.querySelectorAll('a[href], button, [role="button"], [onclick], [data-url]');
                for (const el of els) {
                    const href = el.getAttribute('href') || el.getAttribute('data-url') || '';
                    const text = (el.innerText || el.textContent || '').trim().toLowerCase();
                    const isApk = href.toLowerCase().includes('.apk');
                    const isApp = text.includes('download apk') || text.includes('download app') || 
                                  text.includes('install app') || text.includes('android app') ||
                                  (text.includes('download') && (text.includes('app') || text.includes('android')));
                    if (isApk || isApp) {
                        found.push({
                            url: href || text,
                            text: text
                        });
                    }
                }
            }
            return found;
        }""")

        for item in apk_links:
            u = item.get("url")
            if u and (u.startswith("http") or u.endswith(".apk") or "/" in u):
                asyncio.create_task(download_apk_in_background(u, current_base, current_dom, "popup_modal", forensic_store))
    except Exception as e:
        logging.debug(f"inspect_and_harvest_dialog_apks error: {e}")


async def inspect_and_harvest_dialog_promos(page: Page, forensic_store: dict = None, domain: str = ""):
    """
    Phase 1.1: Pre-Dismissal Promo Banner & Modal Scanner.
    Inspects visible modals, dialogs, and floating promotion overlays for:
    - On-screen QR codes (Crypto deposit wallets, UPI QR promos)
    - WhatsApp and Telegram promotional channels
    before any dismissal buttons are clicked.
    """
    if forensic_store is None:
        return
    try:
        # Check if any modal/dialog/announcement overlay is currently visible
        has_dialog = await page.evaluate("""() => {
            const dialogs = document.querySelectorAll(
                '[role="dialog"], [aria-modal="true"], .van-dialog, .van-popup, .modal, .ant-modal, ' +
                '[class*="dialog"], [class*="modal"], [class*="announcement"], [class*="notice"], [class*="promo"], ' +
                '[class*="z-[999]"], [class*="z-[5000]"], div.fixed.inset-0:not([class*="pointer-events-none"])'
            );
            for (const d of dialogs) {
                const r = d.getBoundingClientRect();
                if (r.width > 50 && r.height > 50 && window.getComputedStyle(d).display !== 'none') {
                    return true;
                }
            }
            return false;
        }""")

        if has_dialog:
            logging.info("📸 [PRE-DISMISSAL] Detected visible promotional modal/banner. Capturing frame for QR & promo scan...")
            screenshot_bytes = await page.screenshot(full_page=False)
            if screenshot_bytes:
                import numpy as np
                nparr = np.frombuffer(screenshot_bytes, np.uint8)
                img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
                if img is not None:
                    from engine.qr_scanner import scan_all_qr_codes
                    promo_qrs = scan_all_qr_codes(img)
                    for q in promo_qrs:
                        raw_payload = q.get("raw_payload")
                        if raw_payload:
                            promo_list = forensic_store.setdefault("promo_qr_codes", [])
                            if raw_payload not in [p.get("raw_payload") for p in promo_list]:
                                promo_list.append(q)
                                logging.info(f"✔ [PRE-DISMISSAL] Detected Promo QR Code: {q.get('purpose')} -> {raw_payload[:60]}")
    except Exception as e:
        logging.debug(f"Pre-dismissal promo scan error: {e}")


async def harvest_and_dismiss_popups(page: Page, forensic_store: dict = None, domain: str = ""):
    """Inspects modals for APKs and Promo QRs/Contacts then safely dismisses popups."""
    await inspect_and_harvest_dialog_promos(page, forensic_store, domain)
    await inspect_and_harvest_dialog_apks(page, forensic_store, page.url, domain)
    await dismiss_cookie_and_consent_banners(page)
    await dismiss_role_dialogs(page)
    await close_popups(page)



async def phase_homepage_apk_hunt(page: Page, forensic_store: dict = None, base_url: str = "", domain: str = ""):
    """
    Phase 2: Dedicated homepage inspection for Mobile Application (APK) triggers.
    Scans navbar, header buttons, floating download widgets, and app badges.
    """
    logging.info("Phase 2: Dedicated Homepage APK Hunt (with subpage navigation)...")
    if isinstance(base_url, dict) and not isinstance(forensic_store, dict):
        forensic_store, base_url = base_url, forensic_store
    if not isinstance(forensic_store, dict):
        forensic_store = {}
    current_base = base_url or page.url
    current_dom = domain or urlparse(current_base).netloc.replace("www.", "").lower()

    async def _scan_target_page_for_apks(target_p: Page, source_label: str):
        try:
            apk_triggers = await target_p.evaluate("""() => {
                const results = [];
                const elements = document.querySelectorAll(
                    'a[href*=".apk" i], a[download*=".apk" i], [class*="download" i], [id*="download" i], ' +
                    '[class*="app-down" i], [class*="float-app" i], [class*="appDownload" i], ' +
                    'a[href*="apk" i], a[href*="app-download" i], a[href*="getapp" i]'
                );
                for (const el of elements) {
                    const href = el.getAttribute('href') || el.getAttribute('data-href') || el.getAttribute('data-url') || '';
                    const text = (el.innerText || el.textContent || '').trim();
                    const isApk = href.toLowerCase().includes('.apk');
                    const isAppWord = /\\b(app|apk|android)\\b/i.test(text) && /\\b(download|get|install)\\b/i.test(text);
                    if (isApk || isAppWord) {
                        results.push({ url: href, text: text.substring(0, 100) });
                    }
                }
                document.querySelectorAll('a[href]').forEach(a => {
                    const h = a.getAttribute('href') || '';
                    if (h.toLowerCase().includes('.apk') && !results.find(r => r.url === h)) {
                        results.push({ url: h, text: (a.innerText || '').trim().substring(0, 100) });
                    }
                });
                return results;
            }""")
            for trig in apk_triggers:
                u = trig.get("url")
                if u and (u.startswith("http") or u.endswith(".apk") or "/" in u):
                    asyncio.create_task(download_apk_in_background(u, target_p.url, current_dom, source_label, forensic_store))
                    forensic_store.setdefault("active_downloads", []).append({"url": u, "source": source_label})
                    logging.info(f"APK trigger found on {source_label}: {u[:80]}")
        except Exception as e:
            logging.debug(f"APK scan error on {source_label}: {e}")

    await _scan_target_page_for_apks(page, "homepage_widget")

    homepage_url = page.url
    nav_subpage_url = None
    try:
        nav_buttons = page.locator("header a, nav a, .header a, .nav a, a, button").filter(
            has_text=re.compile(r"(app|download\s*app|get\s*app|apk|android\s*app)", re.IGNORECASE)
        )
        count = await nav_buttons.count()
        for i in range(min(count, 5)):
            btn = nav_buttons.nth(i)
            if await btn.is_visible():
                href = await btn.get_attribute("href")
                if href:
                    if ".apk" in href.lower():
                        asyncio.create_task(download_apk_in_background(href, homepage_url, current_dom, "homepage_navbar_direct", forensic_store))
                        forensic_store.setdefault("active_downloads", []).append({"url": href, "source": "homepage_navbar_direct"})
                    elif any(kw in href.lower() for kw in ["download", "app", "apk", "getapp", "mobile"]):
                        nav_subpage_url = href
                        logging.info(f"Found app download subpage link: {href}")
                        break
    except Exception as e:
        logging.warning(f"Nav APK button scan error: {e}")

    subpage_candidates = []
    if nav_subpage_url:
        subpage_candidates.insert(0, nav_subpage_url)

    base_root = homepage_url.rstrip("/").split("#")[0]
    for suffix in ["/app-download", "/download", "/app", "/mobile-app", "/getapp", "/download-app"]:
        candidate = base_root + suffix
        if candidate not in subpage_candidates:
            subpage_candidates.append(candidate)

    # Use isolated temporary probe page so we never hijack or strand the main session tab
    probe_page = None
    try:
        if hasattr(page, "context") and page.context:
            probe_page = await page.context.new_page()
    except Exception:
        probe_page = None

    active_probe = probe_page if probe_page else page

    try:
        for subpage_url in subpage_candidates[:4]:
            try:
                parsed = urlparse(subpage_url if subpage_url.startswith("http") else base_root + "/" + subpage_url.lstrip("/"))
                full_subpage = parsed.geturl() if parsed.scheme else base_root + subpage_url

                logging.info(f"APK Subpage Probe: probing {full_subpage}")
                resp = await active_probe.goto(full_subpage, wait_until="domcontentloaded", timeout=8000)
                if resp and resp.status in (200, 304):
                    await active_probe.wait_for_timeout(1500)
                    await _scan_target_page_for_apks(active_probe, f"apk_subpage:{full_subpage}")
                    if forensic_store.get("apks"):
                        logging.info(f"APK found on subpage {full_subpage}! Stopping subpage probe.")
                        break
            except Exception as e:
                logging.debug(f"Subpage probe {subpage_url} failed: {e}")
    finally:
        if probe_page:
            try:
                await probe_page.close()
            except Exception:
                pass
        elif page.url != homepage_url:
            try:
                await page.goto(homepage_url, wait_until="domcontentloaded", timeout=8000)
            except Exception:
                pass
