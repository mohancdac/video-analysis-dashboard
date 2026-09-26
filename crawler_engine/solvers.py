import io
import re
import time
import random
import logging
import base64
import cv2
import numpy as np
import pytesseract
from PIL import Image as PILImage
from playwright.async_api import Page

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
                        "i know", "confirm", "got it", "ok", "agree", "skip", "understood"
                    ]);

                    const dialogs = Array.from(
                        document.querySelectorAll(
                            '[role="dialog"], [aria-modal="true"], .van-dialog, .van-popup, .modal, .ant-modal, [class*="dialog"], [class*="modal"]'
                        )
                    );

                    for (const dialog of dialogs) {
                        if (!visible(dialog)) continue;

                        const isAuth = (dialog.matches && dialog.matches('.loginModal, [class*="loginModal"], [class*="login-modal"]')) ||
                            Boolean(dialog.querySelector('input[type="password"], input#username, input#password, form[action*="login"]'));
                        if (isAuth) continue;

                        const controls = Array.from(
                            dialog.querySelectorAll(
                                'button, [role="button"], input[type="button"], a, i.van-icon-cross, .van-popup__close-icon, .close, .close-btn, .modal-close'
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

                            for (const safe of safeLabels) {
                                if (label.includes(safe)) {
                                    try {
                                        control.scrollIntoView({ block: "center", inline: "center" });
                                        control.click();
                                        return true;
                                    } catch (_) {}
                                }
                            }
                        }
                    }

                    const overlays = Array.from(document.querySelectorAll('.van-overlay, .modal-backdrop'));
                    for (const ov of overlays) {
                        if (visible(ov) && !dialogs.some(d => visible(d))) {
                            ov.remove();
                            return true;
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
    await dismiss_role_dialogs(page)
    try:
        close_selectors = [
            "button:has-text('Close')", "button:has-text('Skip')",
            "button:has-text('I know')", "button:has-text('Confirm')",
            ".close", ".close-btn", ".modal-close", ".btn-close",
            ".van-popup__close-icon", "i.van-icon-cross",
            "[aria-label='Close']", "[aria-label='close']",
            "i.fa-times", "i.fa-close", "svg.close-icon",
            "div:has-text('✕')", "span:has-text('✕')",
            "div:has-text('✖')", "span:has-text('✖')",
            ".absolute.top-4.right-4 button",
            ".absolute > button:has(svg)"
        ]
        for sel in close_selectors:
            locs = page.locator(sel)
            count = await locs.count()
            for i in range(count):
                loc = locs.nth(i)
                if await loc.is_visible():
                    try:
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

