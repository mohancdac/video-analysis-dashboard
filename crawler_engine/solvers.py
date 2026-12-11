import io
import re
import time
import random
import logging
import json
import hashlib
import base64
import cv2
import numpy as np
import pytesseract
from PIL import Image as PILImage
from urllib.parse import urlparse
from playwright.async_api import Page
from crawler_engine.omniparser_fallback import omniparser_click_by_intent

async def solve_slider_puzzle(page: Page, search_scope=None, max_wait_sec: float = 4.0) -> bool:
    """
    Detects and solves drag-and-drop verification sliders (GeeTest, Vant UI slider, custom puzzle pieces).
    Supports precision OpenCV edge template matching for picture puzzle captchas.
    """
    scope = page
    start_time = time.time()

    while time.time() - start_time < max_wait_sec:
        try:
            for _ in range(12):
                has_captcha_ui = await page.locator(".captcha, .van-popup--center, [class*='captcha']").count() > 0
                if not has_captcha_ui:
                    break
                imgs_ready = await page.evaluate('''() => {
                    const bg = document.querySelector('.captcha_background, img[class*="background"]');
                    const slider = document.querySelector('.captcha_slider, img[class*="slider"]');
                    return Boolean(bg && slider && bg.src && slider.src && bg.naturalWidth > 0);
                }''')
                if imgs_ready:
                    break
                await page.wait_for_timeout(200)

            puzzle_info = await page.evaluate('''() => {
                const bg = document.querySelector('.captcha_background, img[class*="background"], canvas[class*="background"]');
                const slider = document.querySelector('.captcha_slider, img[class*="slider"], canvas[class*="slider"]');
                const handler = document.querySelector('.captcha_handler, .van-slider__button, .geetest_slider_button, .geetest_btn, .slider-btn, .slide-btn, .drag-btn, .handler, [class*="captcha_handler"], [class*="slide"] [class*="button"]');
                if (!bg || !slider || !handler) return null;
                const bgRect = bg.getBoundingClientRect();
                const hRect = handler.getBoundingClientRect();
                if (bgRect.width === 0 || hRect.width === 0) return null;
                return {
                    bg_src: bg.src || null,
                    slider_src: slider.src || null,
                    bg_w: bgRect.width,
                    bg_h: bgRect.height,
                    orig_w: bg.naturalWidth || bgRect.width,
                    orig_h: bg.naturalHeight || bgRect.height,
                    handler_x: hRect.x + hRect.width / 2,
                    handler_y: hRect.y + hRect.height / 2,
                };
            }''')

            if puzzle_info and puzzle_info.get("bg_src") and puzzle_info.get("slider_src"):
                logging.info("Detected image-based puzzle captcha. Computing target offset via OpenCV...")
                bg_src = puzzle_info["bg_src"]
                slider_src = puzzle_info["slider_src"]

                if "," in bg_src and "," in slider_src:
                    bg_bytes = base64.b64decode(bg_src.split(",", 1)[1])
                    slider_bytes = base64.b64decode(slider_src.split(",", 1)[1])

                    bg_img = cv2.imdecode(np.frombuffer(bg_bytes, np.uint8), cv2.IMREAD_COLOR)
                    slider_img = cv2.imdecode(np.frombuffer(slider_bytes, np.uint8), cv2.IMREAD_UNCHANGED)

                    if bg_img is not None and slider_img is not None and len(slider_img.shape) >= 3 and slider_img.shape[2] == 4:
                        alpha = slider_img[:, :, 3]
                        y_indices, x_indices = np.where(alpha > 0)
                        if len(y_indices) > 0 and len(x_indices) > 0:
                            y1, y2 = np.min(y_indices), np.max(y_indices)
                            x1, x2 = np.min(x_indices), np.max(x_indices)
                            piece = slider_img[y1:y2+1, x1:x2+1, :3]

                            bg_gray = cv2.cvtColor(bg_img, cv2.COLOR_BGR2GRAY)
                            piece_gray = cv2.cvtColor(piece, cv2.COLOR_BGR2GRAY)

                            bg_edges = cv2.Canny(bg_gray, 100, 200)
                            piece_edges = cv2.Canny(piece_gray, 100, 200)

                            res = cv2.matchTemplate(bg_edges, piece_edges, cv2.TM_CCOEFF_NORMED)
                            min_val, max_val, min_loc, max_loc = cv2.minMaxLoc(res)
                            target_x = max_loc[0]

                            scale = puzzle_info["bg_w"] / (puzzle_info["orig_w"] or 1)
                            render_drag_distance = (target_x - x1) * scale

                            logging.info(f"OpenCV matched puzzle cutout at x={target_x}. Render drag distance: {render_drag_distance:.1f}px")
                            start_x = puzzle_info["handler_x"]
                            start_y = puzzle_info["handler_y"]

                            await page.mouse.move(start_x, start_y)
                            await page.mouse.down()
                            steps = 25
                            for s in range(1, steps + 1):
                                cur_x = start_x + (render_drag_distance * (s / steps))
                                cur_y = start_y + (np.sin(s) * 1.5)
                                await page.mouse.move(cur_x, cur_y)
                                await page.wait_for_timeout(random.randint(12, 22))
                            await page.wait_for_timeout(80)
                            await page.mouse.up()
                            await page.wait_for_timeout(1500)
                            logging.info("OpenCV puzzle slider drag completed successfully.")
                            return True
        except Exception as err:
            logging.debug(f"OpenCV puzzle solver error: {err}")

        slider_knob_selectors = [
            ".captcha_handler", ".van-slider__button", ".geetest_slider_button", ".geetest_btn",
            ".slider-btn", ".slide-btn", ".nc_iconfont.btn_slide", ".btn_slide",
            "[class*='captcha_handler']", "[class*='slider'] [class*='button']",
            "[class*='slider'] [class*='btn']", "[class*='slide'] [class*='btn']",
            ".drag-btn", ".handler", ".slide-verify-slider-mask-item", ".yidun_slider",
            ".yidun_drag_button", ".nc_iconfont", "[class*='drag']",
            "[class*='verify'] [class*='btn']", "[class*='verify'] [class*='button']",
            "[class*='puzzle'] [class*='btn']", "[aria-label*='slide']",
            "[aria-label*='drag']", "[title*='slide']", "[title*='drag']"
        ]
        track_selectors = [
            ".captcha__bar", ".captcha_progress_bar", ".van-slider", ".geetest_slider",
            ".slider-track", ".slide-track", ".nc_scale", "[class*='slider-bar']",
            "[class*='slider_track']", ".slide-verify-slider-mask", ".yidun_slider_track",
            "[class*='verify-bar']", "[class*='puzzle-bar']"
        ]

        for k_sel in slider_knob_selectors:
            knob = scope.locator(k_sel).first
            if await knob.count() > 0 and await knob.is_visible():
                try:
                    box = await knob.bounding_box()
                    if not box:
                        continue

                    track_width = 260
                    for t_sel in track_selectors:
                        track = scope.locator(t_sel).first
                        if await track.count() > 0 and await track.is_visible():
                            t_box = await track.bounding_box()
                            if t_box and t_box["width"] > box["width"]:
                                track_width = t_box["width"] - box["width"]
                                break

                    start_x = box["x"] + box["width"] / 2
                    start_y = box["y"] + box["height"] / 2

                    logging.info(f"Detected verification slider knob ({k_sel}). Drag distance: {track_width:.0f}px")

                    for attempt in range(3):
                        await page.mouse.move(start_x, start_y)
                        await page.wait_for_timeout(random.randint(80, 150))
                        await page.mouse.down()
                        await page.wait_for_timeout(random.randint(50, 100))

                        steps = 30
                        jitter_y = random.uniform(-1.5, 1.5)
                        for s in range(1, steps + 1):
                            t = s / steps
                            if t < 0.5:
                                eased = 4 * t * t * t
                            else:
                                eased = 1 - ((-2 * t + 2) ** 3) / 2
                            overshoot = track_width * 0.03 if s == steps - 2 else 0
                            curr_x = start_x + (track_width + overshoot) * eased
                            curr_y = start_y + jitter_y * np.sin(t * np.pi)
                            await page.mouse.move(curr_x, curr_y)
                            await page.wait_for_timeout(random.randint(8, 18))

                        await page.wait_for_timeout(random.randint(100, 200))
                        await page.mouse.up()
                        await page.wait_for_timeout(1500)

                        still_visible = await knob.is_visible()
                        if not still_visible:
                            logging.info(f"Slider knob drag ACCEPTED on attempt {attempt + 1}.")
                            return True

                        logging.info(f"Slider attempt {attempt + 1} not accepted. Retrying with variation...")
                        await page.wait_for_timeout(500)
                        track_width = track_width * (1.0 + 0.05 * (attempt + 1))

                    return True
                except Exception as ex:
                    logging.debug(f"Slider drag failed ({k_sel}): {ex}")

        await page.wait_for_timeout(500)

    return False


async def dismiss_cookie_and_consent_banners(page: Page) -> bool:
    """
    Multi-Layered Cookie & Consent Management Platform (CMP) Solver.
    Dismisses Cookiebot, OneTrust, Didomi, Quantcast, Klaro, Complianz, Usercentrics,
    and generic 'Allow all' / 'Accept all' cookie and age-verification dialogs.

    Layer 1: Deterministic Multi-Vendor Selectors (Playwright DOM).
    Layer 2: Multi-Frame & Shadow DOM Traversal across all page frames.
    Layer 3: Visual & Coordinate Click Fallback (Playwright Mouse).
    Layer 4: Nuclear DOM Purge & Body Scroll Unlock Fallback.
    """
    dismissed = False

    # --- LAYER 1: Deterministic Multi-Vendor Selectors (Top Frame) ---
    cmp_selectors = [
        # Cookiebot / Usercentrics (Playtech, etc.)
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
        "#CybotCookiebotDialogBodyLevelButtonAccept",
        "#CybotCookiebotDialogBodyButtonAccept",
        "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowallSelection",
        "a#CybotCookiebotDialogClose",
        "[data-cybot='accept-all']",

        # OneTrust / Optanon
        "#onetrust-accept-btn-handler",
        "#onetrust-reject-all-handler",
        ".onetrust-close-btn-handler",
        "button#accept-recommended-btn-handler",

        # Didomi / Quantcast / Klaro / Complianz / TrustArc / Iubenda
        "#didomi-notice-agree-button",
        "button[id*='didomi-notice-agree']",
        ".qc-cmp2-summary-buttons button[mode='primary']",
        "button[mode='primary']:has-text('AGREE')",
        ".cm-btn-success",
        ".cm-btn-accept-all",
        ".cmplz-accept",
        ".cmplz-btn.cmplz-accept",
        ".trustarc-agree-btn",
        ".iubenda-cs-accept-btn",

        # Universal Semantic Consent Buttons (Exact + Substring Match)
        "button:has-text('Allow all')",
        "button:has-text('Allow All')",
        "a:has-text('Allow all')",
        "button:has-text('Accept all')",
        "button:has-text('Accept All')",
        "a:has-text('Accept all')",
        "button:has-text('Accept all cookies')",
        "button:has-text('Allow all cookies')",
        "button:has-text('Accept Cookies')",
        "button:has-text('Allow Cookies')",
        "button:has-text('I Agree')",
        "button:has-text('I agree')",
        "button:has-text('I Accept')",
        "button:has-text('I accept')",
        "button:has-text('Agree & Continue')",
        "button:has-text('Accept & Continue')",
        "button:has-text('Accept all selection')",
        "[aria-label*='Allow all' i]",
        "[aria-label*='Accept all' i]",
        "[aria-label*='Accept cookies' i]",

        # Age Gate / Legal Gambling Age Confirmation
        "button:has-text('I am over 18')",
        "button:has-text('Over 18')",
        "button:has-text('18+')",
        "button:has-text('Yes, I am')",
        "a:has-text('Enter site')",
        "button:has-text('Enter site')"
    ]

    # Try top-level page selectors first
    for sel in cmp_selectors:
        try:
            loc = page.locator(sel).first
            if await loc.count() > 0 and await loc.is_visible():
                logging.info(f"✔ Found Cookie/Consent banner button ({sel}). Clicking...")
                await loc.click(force=True, timeout=2000)
                await page.wait_for_timeout(600)
                dismissed = True
                break
        except Exception as e:
            logging.debug(f"CMP top-frame click error ({sel}): {e}")

    # --- LAYER 2: Multi-Frame & Shadow DOM Traversal ---
    if not dismissed:
        try:
            for frame in page.frames:
                if frame == page.main_frame:
                    continue
                for sel in cmp_selectors[:15]:  # Key vendor selectors for iframes
                    try:
                        loc = frame.locator(sel).first
                        if await loc.count() > 0 and await loc.is_visible():
                            logging.info(f"✔ Found Cookie/Consent banner inside iframe ({frame.url[:40]}... -> {sel}). Clicking...")
                            await loc.click(force=True, timeout=2000)
                            await page.wait_for_timeout(600)
                            dismissed = True
                            break
                    except Exception:
                        continue
                if dismissed:
                    break
        except Exception as e:
            logging.debug(f"CMP iframe search error: {e}")

    # --- LAYER 3: Visual / Coordinate Click Fallback ---
    if not dismissed:
        try:
            btn_box = await page.evaluate('''() => {
                const cookiebot = document.querySelector('#CybotCookiebotDialog, #onetrust-banner-sdk, [class*="cookie" i]');
                if (!cookiebot) return null;
                const buttons = Array.from(cookiebot.querySelectorAll('button, a, [role="button"]'));
                for (const b of buttons) {
                    const txt = (b.innerText || b.textContent || '').trim().toLowerCase();
                    if (txt.includes('allow all') || txt.includes('accept all') || txt.includes('accept') || txt.includes('allow') || txt.includes('agree')) {
                        const r = b.getBoundingClientRect();
                        if (r.width > 10 && r.height > 10) {
                            return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
                        }
                    }
                }
                return null;
            }''')
            if btn_box and isinstance(btn_box, dict) and 'x' in btn_box:
                logging.info(f"✔ Visual Coordinate Click on Consent Button at ({btn_box['x']:.1f}, {btn_box['y']:.1f})...")
                await page.mouse.click(btn_box['x'], btn_box['y'])
                await page.wait_for_timeout(600)
                dismissed = True
        except Exception as e:
            logging.debug(f"Visual CMP coordinate click error: {e}")

    # --- LAYER 4: Nuclear DOM Purge & Body Unlock Fallback ---
    try:
        purged = await page.evaluate('''() => {
            let removedAny = false;

            // 1. Target Cookiebot underlay and dialog
            const cookiebotNodes = document.querySelectorAll(
                '#CybotCookiebotDialog, #CybotCookiebotDialogBodyUnderlay, ' +
                '[id*="Cookiebot" i], [class*="Cookiebot" i]'
            );
            if (cookiebotNodes.length > 0) {
                cookiebotNodes.forEach(el => el.remove());
                removedAny = true;
            }

            // 2. Target OneTrust, Didomi, Quantcast, and general cookie banners
            const cmpNodes = document.querySelectorAll(
                '#onetrust-consent-sdk, #onetrust-banner-sdk, .onetrust-pc-dark-filter, ' +
                '[id*="cookie-banner" i], [class*="cookie-banner" i], ' +
                '[id*="cookie-consent" i], [class*="cookie-consent" i], ' +
                '[id*="consent-banner" i], [class*="consent-banner" i], ' +
                '.qc-cmp2-container, #didomi-host, #didomi-popup'
            );
            if (cmpNodes.length > 0) {
                cmpNodes.forEach(el => el.remove());
                removedAny = true;
            }

            // 3. Unlock document scrolling and clear backdrop pointer-events block
            const html = document.documentElement;
            const body = document.body;
            if (html) {
                html.style.overflow = 'auto';
                html.style.position = 'static';
                html.classList.remove('CybotCookiebotDialogActive');
            }
            if (body) {
                body.style.overflow = 'auto';
                body.style.position = 'static';
                body.classList.remove('CybotCookiebotDialogActive', 'has-cookie-banner', 'modal-open', 'stop-scrolling');
            }

            return removedAny;
        }''')
        if purged:
            logging.info("✔ Successfully purged Cookie/Consent banner DOM elements and restored page scroll.")
            dismissed = True
    except Exception as e:
        logging.debug(f"DOM purge error: {e}")

    return dismissed


async def dismiss_role_dialogs(page: Page, max_attempts: int = 3) -> int:
    """
    Advanced JavaScript Modal & Announcement Buster.
    Inspects [role='dialog'], [aria-modal='true'], and Vant UI modals (.van-dialog, .van-popup, .van-overlay).
    Safely clicks dismiss, close, cancel, and confirmation buttons without breaking login forms.
    """
    dismissed = 0
    for _ in range(max_attempts):
        try:
            clicked = await page.evaluate(
                """
                () => {
                    const normalize = s => (s || "").replace(/\\s+/g, " ").trim().toLowerCase();

                    const visible = el => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        const s = getComputedStyle(el);
                        return (
                            r.width > 2 &&
                            r.height > 2 &&
                            s.display !== "none" &&
                            s.visibility !== "hidden" &&
                            Number(s.opacity || 1) > 0
                        );
                    };

                    const safeLabels = new Set([
                        "close", "dismiss", "no thanks", "no thank you", "not now",
                        "maybe later", "later", "cancel", "x", "×", "✕", "✖",
                        "i know", "confirm", "got it", "ok", "agree", "skip", "understood",
                        "allow all", "allow", "accept all", "accept", "allow selection",
                        "accept cookies", "allow cookies", "i accept", "i agree",
                        "agree & continue", "accept & continue", "yes", "i am over 18", "18+", "enter", "enter site"
                    ]);

                    const dialogs = Array.from(
                        document.querySelectorAll(
                            '[role="dialog"], [aria-modal="true"], .van-dialog, .van-popup, .modal, .ant-modal, ' +
                            '#CybotCookiebotDialog, #onetrust-banner-sdk, #onetrust-consent-sdk, [class*="cookie" i], [id*="cookie" i], ' +
                            '[class*="dialog"], [class*="modal"], [class*="z-[999]"], [class*="z-[5000]"], div.fixed.inset-0:not([class*="pointer-events-none"]), ' +
                            '.ui-overlay, .isShowFrostedGlassEffect, [class*="ui-overlay"], [class*="FrostedGlassEffect"], .wg-fixed-no-desktop'
                        )
                    );

                    for (const dialog of dialogs) {
                        if (!visible(dialog)) continue;

                        const isAuth = (dialog.matches && dialog.matches('.loginModal, [class*="loginModal"], [class*="login-modal"]')) ||
                            Boolean(dialog.querySelector('input[type="password"], input#username, input#password, form[action*="login"]'));
                        if (isAuth) continue;

                        const controls = Array.from(
                            dialog.querySelectorAll(
                                'button, [role="button"], input[type="button"], a, i.van-icon-cross, .van-popup__close-icon, .close, .close-btn, .modal-close, button.rounded-full, button[class*="-top-"], [class*="-top-"] button, .btn-close, [class*="close" i], [class*="btn-close" i]'
                            )
                        );

                        for (const control of controls) {
                            if (!visible(control)) continue;

                            const label = normalize(
                                control.getAttribute("aria-label") ||
                                control.getAttribute("title") ||
                                control.innerText ||
                                control.value ||
                                control.className
                            );

                            const isCloseClass = label.includes("rounded-full") || label.includes("-top-") || label.includes("close") || label.includes("btn-close");
                            const hasSvgOnly = control.querySelector("svg") && (!control.innerText || control.innerText.trim().length === 0);

                            for (const safe of safeLabels) {
                                if (label.includes(safe) || isCloseClass || hasSvgOnly) {
                                    try {
                                        control.scrollIntoView({ block: "center", inline: "center" });
                                        control.click();
                                        return true;
                                    } catch (_) {}
                                }
                            }
                        }
                    }

                    const overlays = Array.from(document.querySelectorAll('.van-overlay, .modal-backdrop, .ui-overlay, .isShowFrostedGlassEffect, .wg-fixed-no-desktop'));
                    for (const ov of overlays) {
                        if (visible(ov)) {
                            // Try clicking any close button inside or adjacent
                            const closeBtn = ov.querySelector('button, [class*="close" i], [aria-label="close" i], svg');
                            if (closeBtn) {
                                try { closeBtn.click(); return true; } catch (_) {}
                            }
                            // If overlay is blocking and has no interactive form, safely remove it
                            const hasInput = Boolean(ov.querySelector('input, form'));
                            if (!hasInput) {
                                ov.remove();
                                return true;
                            }
                        }
                    }

                    return false;
                }
                """
            )
            if not clicked:
                break
            dismissed += 1
            await page.wait_for_timeout(300)
        except Exception:
            break

    return dismissed


async def wait_for_rendering(page: Page, timeout_ms: int = 15000, poll_ms: int = 500) -> bool:
    """
    Bounded Playwright readiness check for client-rendered SPAs (Vue/React/Vant UI).
    Ensures DOM tree is painted before attempting to interact with fields.
    """
    deadline = time.monotonic() + timeout_ms / 1000.0
    while time.monotonic() < deadline:
        try:
            has_content = await page.evaluate(
                """() => {
                    const body = document.body;
                    if (!body) return false;
                    const text = (body.innerText || '').trim();
                    if (text.length > 25) return true;
                    const interactive = body.querySelectorAll('button, a, input, img, canvas, [role="button"], [role="tab"], .van-tab, .van-button');
                    if (interactive.length >= 3) return true;
                    const root = document.querySelector('#root, #app, main, .app-container, [id*="root"]');
                    if (root && (root.children.length > 1 || (root.innerText || '').trim().length > 15)) {
                        return true;
                    }
                    return false;
                }"""
            )
        except Exception:
            has_content = False

        await dismiss_role_dialogs(page)

        if has_content:
            await page.wait_for_timeout(400)
            await dismiss_role_dialogs(page)
            return True

        await page.wait_for_timeout(poll_ms)

    await dismiss_role_dialogs(page)
    return False


async def close_popups(page: Page):
    """Attempt to find and close promotional popups / modals using both JS and Playwright selectors."""
    await dismiss_cookie_and_consent_banners(page)
    await dismiss_role_dialogs(page)
    try:
        close_selectors = [
            # Cookie & Consent banners (Cookiebot, OneTrust, etc.)
            "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
            "#CybotCookiebotDialogBodyLevelButtonAccept",
            "#CybotCookiebotDialogBodyButtonAccept",
            "#onetrust-accept-btn-handler",
            "button:has-text('Allow all')", "button:has-text('Allow All')",
            "button:has-text('Accept all')", "button:has-text('Accept All')",
            "button:has-text('Accept all cookies')", "button:has-text('Allow all cookies')",
            "button:has-text('Accept Cookies')", "button:has-text('Allow Cookies')",
            "button:has-text('I Agree')", "button:has-text('I agree')",
            "button:has-text('I Accept')", "button:has-text('I accept')",
            "button:has-text('I am over 18')", "button:has-text('18+')",
            "button:has-text('Close')", "button:has-text('Skip')",
            "button:has-text('I know')", "button:has-text('Confirm')",
            "button:has-text('OK')", "a:has-text('OK')", "a:has-text('Ok')",
            "button:has-text('Got it')", "a:has-text('Got it')",
            "button:has-text('Agree')", "a:has-text('Agree')",
            ".close", ".close-btn", ".modal-close", ".btn-close", ".close-mod",
            ".van-popup__close-icon", "i.van-icon-cross",
            "[aria-label='Close']", "[aria-label='close']",
            "i.fa-times", "i.fa-close", "svg.close-icon",
            "div:has-text('✕')", "span:has-text('✕')",
            "div:has-text('✖')", "span:has-text('✖')",
            ".absolute.top-4.right-4 button",
            ".absolute > button:has(svg)",
            ".absolute.-top-6.right-4",
            "button.rounded-full.bg-black",
            "button[class*='-top-']",
            "div.fixed.inset-0 button.rounded-full",
            "div[class*='z-[999]'] button",
            "div.fixed.inset-0 button"
        ]
        for sel in close_selectors:
            locs = page.locator(sel)
            count = await locs.count()
            for i in range(count):
                loc = locs.nth(i)
                if await loc.is_visible():
                    try:
                        # 1. Skip external help/support anchor links disguised as close/OK buttons
                        is_external_link = await loc.evaluate("""(el) => {
                            if (el.tagName.toLowerCase() !== 'a') return false;
                            const href = (el.getAttribute('href') || '').toLowerCase();
                            const target = (el.getAttribute('target') || '').toLowerCase();
                            if (target === '_blank') return true;
                            if (href.includes('support.microsoft') || href.includes('google.com') || href.includes('mozilla.org') || href.includes('apple.com') || href.includes('help')) {
                                return true;
                            }
                            if (href.startsWith('http://') || href.startsWith('https://')) {
                                const currentHost = window.location.hostname.replace('www.', '');
                                try {
                                    const linkHost = new URL(href).hostname.replace('www.', '');
                                    if (currentHost && linkHost && currentHost !== linkHost) {
                                        return true;
                                    }
                                } catch (e) {
                                    return true;
                                }
                            }
                            return false;
                        }""")
                        if is_external_link:
                            continue

                        inside_login = await loc.evaluate("""(el) => {
                            const modal = el.closest('.loginModal, [class*="loginModal"], [class*="login-modal"], form, .modal, [role="dialog"]');
                            if (modal && modal.querySelector('input[type="password"], input#username, input#password')) {
                                return true;
                            }
                            return false;
                        }""")
                        if inside_login:
                            continue
                    except Exception:
                        pass
                    logging.info(f"Found popup close button ({sel}). Clicking...")
                    await loc.click(force=True)
                    await page.wait_for_timeout(1000)
                    break
            else:
                continue
            break

        # Fallback: if high-z-index overlay/modal is still present, try Escape and backdrop click
        try:
            has_overlay = await page.evaluate("""() => {
                const els = Array.from(document.querySelectorAll('.modal, .ksr_popup54, [class*="popup" i], [class*="dialog" i], [class*="overlay" i]'));
                return els.some(el => {
                    const st = window.getComputedStyle(el);
                    return st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity) > 0 && !el.querySelector('input[type="password"]');
                });
            }""")
            if has_overlay:
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(500)
                still_blocked = await page.evaluate("""() => {
                    const els = Array.from(document.querySelectorAll('.modal, .ksr_popup54, [class*="popup" i], [class*="dialog" i], [class*="overlay" i]'));
                    return els.some(el => {
                        const st = window.getComputedStyle(el);
                        return st.display !== 'none' && st.visibility !== 'hidden' && parseFloat(st.opacity) > 0 && !el.querySelector('input[type="password"]');
                    });
                }""")
                if still_blocked:
                    await omniparser_click_by_intent(page, "close_popup", allow_vlm=False, click_delay_ms=800)
        except Exception:
            pass
    except Exception as e:
        logging.debug(f"close_popups error: {e}")


async def bypass_splash_screen(page: Page, wait_timeout: float = 5.0) -> bool:
    """Checks if page is stuck on an interstitial or splash page."""
    try:
        logging.info("Checking for login inputs or game lobbies (up to 5s)...")
        start_check = time.time()
        has_inputs_or_lobby = False

        while time.time() - start_check < wait_timeout:
            inputs = page.locator("input:not([type='hidden'])")
            inputs_count = await inputs.count()
            if inputs_count > 0:
                for i in range(min(inputs_count, 3)):
                    if await inputs.nth(i).is_visible():
                        has_inputs_or_lobby = True
                        break
            if has_inputs_or_lobby:
                break

            lobbies = page.locator("a, button, div").filter(
                has_text=re.compile(r"\b(casino|sports|live|aviator|slots|sportsbook|lobby|inplay)\b", re.IGNORECASE)
            )
            lobbies_count = await lobbies.count()
            if lobbies_count > 0:
                for i in range(min(lobbies_count, 3)):
                    if await lobbies.nth(i).is_visible():
                        has_inputs_or_lobby = True
                        break
            if has_inputs_or_lobby:
                break

            await page.wait_for_timeout(1000)

        if not has_inputs_or_lobby:
            logging.info("No login inputs or game lobbies detected within 5s. Attempting splash bypass...")
            splash_pattern = re.compile(
                r"(official\s*website|play\s*now|enter(\s*website|\s*app|\s*now)?|web\s*version|continue)",
                re.IGNORECASE
            )
            splash_loc = page.locator("a, button, [role='button']").filter(has_text=splash_pattern).first
            if await splash_loc.count() == 0 or not await splash_loc.is_visible():
                splash_loc = page.locator("div, span").filter(has_text=splash_pattern).first

            if await splash_loc.count() > 0 and await splash_loc.is_visible():
                btn_text = (await splash_loc.text_content() or "").strip()
                logging.info(f"Found splash bypass button: '{btn_text}'. Clicking...")
                await splash_loc.click(timeout=5000)
                await page.wait_for_timeout(3000)
                await close_popups(page)
                return True
    except Exception as e:
        logging.warning(f"Error during splash bypass check: {e}")

    return False


async def solve_graphic_captcha(page: Page) -> str:
    """
    Detects and solves 4-digit graphic verification codes using Tesseract OCR.
    Common across Chinese/Asian lottery and gaming platforms.
    """
    captcha_selectors = [
        "img[src*='captcha' i]",
        "img[src*='verify' i]",
        "img[src*='code' i]",
        ".captcha img",
        ".verify-code img",
        "canvas[class*='captcha' i]",
        "canvas[class*='verify' i]",
        ".captcha-img",
        "img.captcha",
        ".van-image img[src*='captcha' i]"
    ]

    for sel in captcha_selectors:
        loc = page.locator(sel).first
        if await loc.count() > 0 and await loc.is_visible():
            try:
                logging.info(f"Detected graphic captcha element ({sel}). Capturing buffer...")
                img_bytes = await loc.screenshot()
                with PILImage.open(io.BytesIO(img_bytes)) as pil_img:
                    gray = pil_img.convert("L")
                    resized = gray.resize((gray.width * 2, gray.height * 2), PILImage.Resampling.LANCZOS)
                    text = pytesseract.image_to_string(
                        resized,
                        config="--psm 7 -c tessedit_char_whitelist=0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
                    ).strip()
                    clean_code = re.sub(r"[^a-zA-Z0-9]", "", text)
                    if clean_code:
                        logging.info(f"Solved graphic captcha OCR: '{clean_code}'")
                        return clean_code
            except Exception as err:
                logging.warning(f"Captcha OCR error on {sel}: {err}")

    return ""


async def solve_cloudflare_turnstile(page: Page, timeout_sec: float = 6.0) -> bool:
    """
    Detects and automatically solves Cloudflare Turnstile / 'Verify you are human' challenge interstitials.
    Zero-overhead: returns immediately if no Cloudflare challenge is present on screen.
    """
    try:
        # Fast non-blocking check
        has_cf = await page.locator("iframe[src*='challenges.cloudflare.com'], iframe[src*='turnstile'], div:has-text('Verify you are human'), div:has-text('Performing security verification'), .cf-turnstile").count() > 0
        if not has_cf:
            return False

        logging.info("🛡 Cloudflare Turnstile / Challenge detected on page. Initiating human solver...")
        start_t = time.time()

        while time.time() - start_t < timeout_sec:
            solved = False

            # Check inside frames
            for frame in page.frames:
                try:
                    if "cloudflare" in (frame.url or "").lower() or "challenge" in (frame.url or "").lower():
                        cb = frame.locator("input[type='checkbox'], div.ctp-checkbox-label, span.mark, div#challenge-stage, label.ctp-checkbox-label").first
                        if await cb.count() > 0 and await cb.is_visible():
                            box = await cb.bounding_box()
                            if box:
                                target_x = box["x"] + box["width"] / 2 + random.uniform(-4, 4)
                                target_y = box["y"] + box["height"] / 2 + random.uniform(-4, 4)
                                await page.mouse.move(target_x, target_y, steps=random.randint(8, 15))
                                await page.wait_for_timeout(random.randint(150, 300))
                                await page.mouse.down()
                                await page.wait_for_timeout(random.randint(50, 120))
                                await page.mouse.up()
                                logging.info(f"✔ Clicked Cloudflare Turnstile checkbox inside iframe: {frame.url}")
                                solved = True
                                break
                except Exception as frame_e:
                    logging.debug(f"Turnstile frame check notice: {frame_e}")

            # Top-level fallback
            if not solved:
                try:
                    top_cb = page.locator("input[type='checkbox'], div.ctp-checkbox-label, [aria-label*='human' i]").first
                    if await top_cb.count() > 0 and await top_cb.is_visible():
                        await top_cb.click(force=True)
                        logging.info("✔ Clicked top-level Cloudflare checkbox trigger.")
                        solved = True
                except Exception:
                    pass

            await page.wait_for_timeout(1500)
            still_has_cf = await page.locator("iframe[src*='challenges.cloudflare.com'], div:has-text('Performing security verification')").count() > 0
            if not still_has_cf:
                logging.info("✔ Cloudflare Turnstile verification cleared successfully!")
                return True

        return False
    except Exception as e:
        logging.debug(f"Cloudflare Turnstile handler notice: {e}")
        return False


async def wait_and_solve_altcha(page: Page, search_scope=None, timeout_sec: float = 8.0) -> bool:
    """
    Detects, synchronizes with, and automatically solves ALTCHA WebAssembly Proof-of-Work (PoW) challenges.
    
    1. Checks if an ALTCHA widget (<altcha-widget>), hidden input (`input[name="altcha"]`), or active challenge is present.
    2. If present:
       - Automatically activates the widget if needed (clicking unverified checkbox / dispatching activation).
       - Waits for the client's WebAssembly / WebWorker solver to complete (`state === 'verified'` or non-empty input).
       - Fast Fallback: If client WASM worker is slow or throttled, extracts the challenge (salt, challenge hash, maxnumber, algorithm, signature),
         solves the SHA-256 Proof-of-Work directly in Python (< 0.2s), and injects the verified payload base64 string into the DOM
         and dispatches reactive events.
    3. Zero overhead on sites without ALTCHA: returns immediately in < 5ms.
    """
    scope = search_scope if search_scope is not None else page
    try:
        # Fast non-blocking detection in DOM
        altcha_info = await page.evaluate('''() => {
            const widget = document.querySelector('altcha-widget, [data-altcha], .altcha, [class*="altcha"]');
            const input = document.querySelector('input[name="altcha"], input[name*="altcha" i], [data-name="altcha"]');
            
            if (!widget && !input && !window._altchaChallenge && !window.altcha) {
                return { detected: false };
            }
            
            let state = 'unverified';
            let val = '';
            let challengeData = null;
            let challengeUrl = '';
            
            if (widget) {
                state = widget.getAttribute('state') || widget.state || 'unverified';
                val = widget.getAttribute('value') || widget.value || '';
                challengeUrl = widget.getAttribute('challengeurl') || '';
                const cJson = widget.getAttribute('challengejson') || (widget._challenge ? JSON.stringify(widget._challenge) : null);
                if (cJson) {
                    try { challengeData = JSON.parse(cJson); } catch(e) {}
                }
            }
            
            if (input && !val) {
                val = input.value || '';
                if (val && val.length > 20) {
                    state = 'verified';
                }
            }
            
            return {
                detected: true,
                state: state,
                value: val,
                hasWidget: Boolean(widget),
                hasInput: Boolean(input),
                hasShadow: Boolean(widget && widget.shadowRoot),
                challengeUrl: challengeUrl,
                challengeData: challengeData
            };
        }''')
        
        if not altcha_info or not altcha_info.get("detected"):
            return False
            
        logging.info("🛡 ALTCHA WebAssembly Proof-of-Work challenge detected on page. Initiating synchronization...")
        
        # 1. If already solved/verified with valid token
        if altcha_info.get("state") == "verified" and altcha_info.get("value") and len(altcha_info.get("value")) > 20:
            logging.info("✔ ALTCHA Proof-of-Work is already verified and populated.")
            return True
            
        # 2. Trigger native verification if unverified
        try:
            await page.evaluate('''() => {
                const widget = document.querySelector('altcha-widget');
                if (widget) {
                    if (widget.shadowRoot) {
                        const cb = widget.shadowRoot.querySelector('input[type="checkbox"]');
                        if (cb && !cb.checked) {
                            cb.click();
                        }
                    }
                    if (typeof widget.verify === 'function') {
                        try { widget.verify(); } catch(e) {}
                    }
                }
            }''')
        except Exception as trig_e:
            logging.debug(f"ALTCHA trigger notice: {trig_e}")
            
        # 3. Wait for client WebAssembly / WebWorker solver
        start_t = time.time()
        while time.time() - start_t < min(timeout_sec, 3.5):
            await page.wait_for_timeout(300)
            status = await page.evaluate('''() => {
                const widget = document.querySelector('altcha-widget, [data-altcha], .altcha, [class*="altcha"]');
                const input = document.querySelector('input[name="altcha"], input[name*="altcha" i], [data-name="altcha"]');
                const val = (widget ? (widget.getAttribute('value') || widget.value || '') : '') || (input ? input.value : '');
                const state = widget ? (widget.getAttribute('state') || widget.state || '') : '';
                return {
                    is_verified: (state === 'verified' || (val && val.length > 20)),
                    value: val
                };
            }''')
            if status.get("is_verified"):
                logging.info("✔ ALTCHA WebAssembly worker solved Proof-of-Work successfully.")
                return True
                
        # 4. Fast Fallback: Solve SHA-256 Proof-of-Work in Python
        logging.info("⚙ Client ALTCHA worker taking longer than expected. Solving PoW in Python engine fallback...")
        
        challenge_obj = altcha_info.get("challengeData")
        if not challenge_obj:
            # Try to extract challenge from DOM or fetch challenge URL
            challenge_obj = await page.evaluate('''async (url) => {
                const widget = document.querySelector('altcha-widget');
                if (widget && widget._challenge) return widget._challenge;
                if (window._altchaChallenge) return window._altchaChallenge;
                
                const cUrl = url || (widget ? widget.getAttribute('challengeurl') : '') || '/api/altcha';
                try {
                    const resp = await fetch(cUrl, { method: 'POST', headers: { 'Accept': 'application/json' } });
                    if (resp.ok) {
                        return await resp.json();
                    }
                    // Try GET fallback
                    const resp2 = await fetch(cUrl, { method: 'GET', headers: { 'Accept': 'application/json' } });
                    if (resp2.ok) {
                        return await resp2.json();
                    }
                } catch(e) {}
                return null;
            }''', altcha_info.get("challengeUrl"))
            
        if challenge_obj and isinstance(challenge_obj, dict) and challenge_obj.get("challenge") and challenge_obj.get("salt"):
            algo = challenge_obj.get("algorithm", "SHA-256").upper()
            target_hash = challenge_obj.get("challenge")
            salt = challenge_obj.get("salt")
            signature = challenge_obj.get("signature", "")
            max_num = int(challenge_obj.get("maxnumber", 2500000))
            
            logging.info(f"Solving ALTCHA challenge in Python ({algo}, max={max_num}, salt='{salt[:8]}...')...")
            pow_start = time.time()
            salt_b = salt.encode('utf-8')
            sol_number = None
            
            if "SHA-512" in algo:
                for n in range(max_num + 1):
                    if hashlib.sha512(salt_b + str(n).encode('utf-8')).hexdigest() == target_hash:
                        sol_number = n
                        break
            else:
                for n in range(max_num + 1):
                    if hashlib.sha256(salt_b + str(n).encode('utf-8')).hexdigest() == target_hash:
                        sol_number = n
                        break
                        
            if sol_number is not None:
                took_ms = int((time.time() - pow_start) * 1000)
                payload_dict = {
                    "algorithm": challenge_obj.get("algorithm", "SHA-256"),
                    "challenge": target_hash,
                    "number": sol_number,
                    "salt": salt,
                    "signature": signature,
                    "took": took_ms
                }
                b64_payload = base64.b64encode(json.dumps(payload_dict, separators=(',', ':')).encode('utf-8')).decode('utf-8')
                
                # Inject solution into DOM and reactive components
                await page.evaluate('''(payloadB64) => {
                    const inputs = document.querySelectorAll('input[name="altcha"], input[name*="altcha" i], [data-name="altcha"]');
                    inputs.forEach(inp => {
                        inp.value = payloadB64;
                        inp.dispatchEvent(new Event('input', { bubbles: true }));
                        inp.dispatchEvent(new Event('change', { bubbles: true }));
                    });
                    
                    const widgets = document.querySelectorAll('altcha-widget, [data-altcha], .altcha, [class*="altcha"]');
                    widgets.forEach(w => {
                        w.value = payloadB64;
                        w.setAttribute('value', payloadB64);
                        w.setAttribute('state', 'verified');
                        if (w.shadowRoot) {
                            const cb = w.shadowRoot.querySelector('input[type="checkbox"]');
                            if (cb) cb.checked = true;
                        }
                        try {
                            w.dispatchEvent(new CustomEvent('statechange', { detail: { state: 'verified' } }));
                            w.dispatchEvent(new CustomEvent('serververification', { detail: { payload: payloadB64 } }));
                        } catch(e) {}
                    });
                    
                    window._altcha = payloadB64;
                }''', b64_payload)
                
                logging.info(f"✔ Successfully solved ALTCHA PoW in Python (number={sol_number} in {took_ms}ms) and injected into DOM.")
                await page.wait_for_timeout(300)
                return True
            else:
                logging.warning(f"Could not find matching PoW number within max={max_num}.")
        else:
            logging.warning("ALTCHA challenge payload could not be extracted from DOM/Network.")
            
        return False
    except Exception as e:
        logging.debug(f"ALTCHA solver handler notice: {e}")
        return False


