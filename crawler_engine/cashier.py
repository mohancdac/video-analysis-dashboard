import re
import json
import asyncio
import logging
from datetime import datetime
from urllib.parse import parse_qs, unquote, urlparse
from playwright.async_api import Page
from crawler_engine.solvers import (
    solve_slider_puzzle,
    close_popups,
    dismiss_role_dialogs,
    solve_cloudflare_turnstile
)
from crawler_engine.auth import check_and_handle_in_crawl_login, human_type
from crawler_engine.omniparser_fallback import omniparser_click_by_intent

async def phase_2_context_exploration(page: Page, state_callback=None, creds: dict = None, otp_callback=None):
    """Non-Critical Phase: Contextual exploration to trigger game lobbies."""
    logging.info("Phase 2: Contextual Exploration...")
    if state_callback:
        state_callback("current_phase", "context")

    await close_popups(page)
    if creds:
        await check_and_handle_in_crawl_login(page, creds, otp_callback)

    try:
        await page.evaluate("window.scrollBy({top: 500, behavior: 'smooth'})")
        await page.wait_for_timeout(2000)

        gambling_links = page.locator("a, button, div, span").filter(
            has_text=re.compile(r"(casino|sports|live|aviator|slots|inplay|cricket)", re.IGNORECASE)
        )
        if await gambling_links.count() > 0:
            target = gambling_links.first
            if await target.is_visible():
                logging.info("Found gaming context link. Clicking...")
                await target.click(timeout=3000)
                await page.wait_for_timeout(2000)
                is_404 = await page.evaluate("() => (/404/i.test(document.body.innerText) && /(oops|not\\s*found|sorry|error)/i.test(document.body.innerText)) || /404/i.test(document.title)")
                if is_404:
                    logging.warning("Detected 404 error page after click. Recovering to home...")
                    back_btn = page.locator("button:has-text('BACK TO HOME'), a:has-text('BACK TO HOME'), text='BACK TO HOME', a[href='/'], a[href*='mobile']").first
                    if await back_btn.count() > 0 and await back_btn.is_visible():
                        await back_btn.click()
                    else:
                        await page.go_back()
                    await page.wait_for_timeout(2000)
                if creds:
                    await check_and_handle_in_crawl_login(page, creds, otp_callback)
        else:
            logging.info("No explicit gaming links found in Phase 2.")
    except Exception as e:
        logging.warning(f"Phase 2 skipped: {e}")


async def phase_3_affiliate_profile(page: Page, state_callback=None, creds: dict = None, otp_callback=None):
    """Non-Critical Phase: Look for Profile/Promotions for MLM evidence."""
    logging.info("Phase 3: Affiliate & Profile Evidence...")
    if state_callback:
        state_callback("current_phase", "affiliate")

    await close_popups(page)
    if creds:
        await check_and_handle_in_crawl_login(page, creds, otp_callback)

    try:
        promo_links = page.locator("a, button, div, span").filter(
            has_text=re.compile(r"(promotion|refer|invite|profile|vip|account|mine)", re.IGNORECASE)
        )
        if await promo_links.count() > 0:
            target = promo_links.first
            if await target.is_visible():
                logging.info("Found Affiliate/Profile link. Clicking...")
                await target.click(timeout=3000)
                await page.wait_for_timeout(2000)
                if creds:
                    await check_and_handle_in_crawl_login(page, creds, otp_callback)
    except Exception as e:
        logging.warning(f"Phase 3 skipped: {e}")


async def audit_form_before_submit(page: Page, forensic_store: dict = None) -> list:
    """
    LEVEL 1 — Pre-Submit Form Audit.
    Scans for blocking form issues and auto-fixes them before submit.
    """
    logging.info("[AUDIT] Running pre-submit form audit...")
    resolved = []

    try:
        issues = await page.evaluate("""() => {
            const issues = [];
            const radioGroups = {};
            document.querySelectorAll('input[type="radio"]:not([disabled])').forEach(r => {
                const key = r.name ||
                    (r.closest('[class*="channel"],[class*="group"],[class*="option"]') || {}).className ||
                    'ungrouped';
                if (!radioGroups[key]) radioGroups[key] = { inputs: [], anyChecked: false };
                radioGroups[key].inputs.push({
                    value: r.value || '',
                    label: (() => {
                        const lbl = r.closest('label') || r.parentElement;
                        return lbl ? lbl.innerText.trim().substring(0, 60) : r.value || 'radio';
                    })()
                });
                if (r.checked) radioGroups[key].anyChecked = true;
            });
            for (const [name, g] of Object.entries(radioGroups)) {
                if (!g.anyChecked)
                    issues.push({ type: 'radio_unselected', name, labels: g.inputs.map(i => i.label) });
            }

            document.querySelectorAll(
                'input[required]:not([type="hidden"]):not([type="radio"]):not([type="checkbox"]), ' +
                'textarea[required], select[required]'
            ).forEach(el => {
                if (!el.value || el.value.trim() === '')
                    issues.push({ type: 'required_empty', tag: el.tagName, name: el.name || el.id || '', placeholder: el.placeholder || '' });
            });

            document.querySelectorAll('select:not([required])').forEach(sel => {
                const val = sel.value;
                const first = sel.options[0] ? sel.options[0].value : '';
                if (!val || val === first || sel.selectedIndex <= 0)
                    issues.push({ type: 'select_unset', name: sel.name || sel.id || '' });
            });

            document.querySelectorAll('input[type="checkbox"][required]:not(:checked)').forEach(cb => {
                issues.push({ type: 'checkbox_unchecked', name: cb.name || cb.id || '' });
            });

            const anyChannelActive = [...document.querySelectorAll('div, span, li')]
                .some(el => /channel\\s*[a-z0-9]+/i.test(el.innerText || '') && 
                            (el.className.includes('active') || el.className.includes('selected') || el.className.includes('check')));
            const anyRadioChecked = [...document.querySelectorAll('input[type="radio"]')].some(r => r.checked);
            
            if (!anyChannelActive && !anyRadioChecked) {
                document.querySelectorAll('label, .label, [class*="choose"], [class*="select-method"]').forEach(lbl => {
                    const t = (lbl.innerText || '').toLowerCase();
                    if (/(choose|select)\\s*(channel|method|option|payment)/i.test(t))
                        issues.push({ type: 'choose_channel_label_present', text: lbl.innerText.trim().substring(0, 60) });
                });
            }

            return issues;
        }""")

        if not issues:
            logging.info("[AUDIT] ✔ No blocking form issues detected. Safe to submit.")
            return resolved

        logging.info(f"[AUDIT] Found {len(issues)} blocking issue(s): {[i['type'] for i in issues]}")

        for issue in issues:
            itype = issue.get("type")

            if itype in ("radio_unselected", "choose_channel_label_present"):
                try:
                    fixed_label = await page.evaluate("""() => {
                        const radios = [...document.querySelectorAll('input[type="radio"]:not([disabled])')];
                        const unchecked = radios.filter(r => !r.checked);
                        if (unchecked.length > 0) {
                            const r = unchecked[0];
                            const lbl = r.closest('label') || r.parentElement;
                            if (lbl) lbl.click();
                            else r.click();
                            r.checked = true;
                            r.dispatchEvent(new Event('change', { bubbles: true }));
                            return (lbl ? lbl.innerText : r.value || 'radio').trim().substring(0, 60);
                        }
                        
                        const customChannels = [...document.querySelectorAll('div, span, li')]
                            .filter(el => /channel\\s*[a-z0-9]+/i.test(el.innerText || ''))
                            .filter(el => el.children.length === 0 || el.innerText.trim().length < 20)
                            .filter(el => {
                                const classes = (el.className || '').toLowerCase();
                                return !classes.includes('active') && !classes.includes('selected') && !classes.includes('check');
                            });
                            
                        if (customChannels.length > 0) {
                            customChannels[0].click();
                            return customChannels[0].innerText.trim().substring(0, 60);
                        }
                        return null;
                    }""")
                    if fixed_label:
                        logging.info(f"[AUDIT] ✔ Auto-selected radio: '{fixed_label}'")
                        resolved.append({"fixed": "radio_selected", "label": fixed_label})
                        if forensic_store is not None:
                            ch = forensic_store.setdefault("deposit_channels", [])
                            if fixed_label not in ch:
                                ch.append(fixed_label)
                        await page.wait_for_timeout(600)
                except Exception as e:
                    logging.debug(f"[AUDIT] Radio fix error: {e}")

            elif itype == "required_empty":
                name = issue.get("name", "").lower()
                placeholder = issue.get("placeholder", "").lower()
                default_val = "5000"
                if any(k in name + placeholder for k in ["phone", "mobile", "tel"]):
                    default_val = "9999999999"
                elif any(k in name + placeholder for k in ["name", "user"]):
                    default_val = "User"
                elif any(k in name + placeholder for k in ["email"]):
                    default_val = "user@example.com"
                elif any(k in name + placeholder for k in ["utr", "ref", "reference"]):
                    default_val = "UTR" + str(int(asyncio.get_event_loop().time()))[-8:]
                try:
                    target = page.locator(
                        f"input[name='{issue.get('name')}']" if issue.get("name")
                        else f"input[required]:not([type='hidden']):not([type='radio']):not([type='checkbox'])"
                    ).first
                    if await target.count() > 0 and await target.is_visible():
                        await target.fill(default_val)
                        await page.wait_for_timeout(300)
                        logging.info(f"[AUDIT] ✔ Filled required field '{name}' with '{default_val}'")
                        resolved.append({"fixed": "required_filled", "name": name, "value": default_val})
                except Exception as e:
                    logging.debug(f"[AUDIT] Required field fill error: {e}")

            elif itype == "select_unset":
                try:
                    sel_name = issue.get("name", "")
                    sel_loc = page.locator(f"select[name='{sel_name}']" if sel_name else "select").first
                    if await sel_loc.count() > 0 and await sel_loc.is_visible():
                        options = await sel_loc.evaluate("el => [...el.options].slice(1).map(o => o.value)")
                        if options:
                            await sel_loc.select_option(options[0])
                            await page.wait_for_timeout(300)
                            logging.info(f"[AUDIT] ✔ Selected dropdown option: '{options[0]}' for '{sel_name}'")
                            resolved.append({"fixed": "select_set", "name": sel_name, "value": options[0]})
                except Exception as e:
                    logging.debug(f"[AUDIT] Dropdown fix error: {e}")

            elif itype == "checkbox_unchecked":
                try:
                    cb_name = issue.get("name", "")
                    cb_loc = page.locator(
                        f"input[type='checkbox'][name='{cb_name}']" if cb_name
                        else "input[type='checkbox'][required]"
                    ).first
                    if await cb_loc.count() > 0 and await cb_loc.is_visible():
                        await cb_loc.check()
                        await page.wait_for_timeout(300)
                        logging.info(f"[AUDIT] ✔ Checked required checkbox: '{cb_name}'")
                        resolved.append({"fixed": "checkbox_checked", "name": cb_name})
                except Exception as e:
                    logging.debug(f"[AUDIT] Checkbox fix error: {e}")

    except Exception as outer_err:
        logging.warning(f"[AUDIT] Form audit outer error: {outer_err}")

    if resolved:
        logging.info(f"[AUDIT] ✔ Resolved {len(resolved)} issue(s): {resolved}")
        await page.wait_for_timeout(500)
    else:
        logging.info("[AUDIT] No auto-fixes applied.")

    return resolved


async def read_and_fix_validation_errors(page: Page, forensic_store: dict = None) -> str:
    """
    LEVEL 2 — Error Feedback Loop.
    """
    error_text = ""
    try:
        error_text = await page.evaluate("""() => {
            const selectors = [
                '[class*="error"]', '[class*="alert"]', '[class*="warn"]',
                '[class*="toast"]', '[class*="snack"]', '[class*="notification"]',
                '[class*="invalid"]', '[class*="tip"]', '[class*="message"]',
                '[role="alert"]', '[role="status"]', '.van-toast', '.ant-message',
                '.el-message', '.swal2-popup', '.modal-body p',
                '.van-dialog', '.van-dialog__content', '.van-dialog__message', '[role="dialog"]'
            ];
            const texts = new Set();
            selectors.forEach(sel => {
                document.querySelectorAll(sel).forEach(el => {
                    const t = (el.innerText || el.textContent || '').trim();
                    if (t && t.length > 3 && t.length < 300) texts.add(t);
                });
            });
            return [...texts].join(' | ').substring(0, 600);
        }""")
    except Exception:
        pass

    if not error_text:
        return ""

    logging.info(f"[ERROR-LOOP] Validation error detected: '{error_text[:200]}'")
    el = error_text.lower()

    if re.search(r"channel.*required|please.*select.*channel|please.*choose.*channel|select.*payment.*method", el):
        logging.info("[ERROR-LOOP] → Fixing: selecting channel radio...")
        await page.evaluate("""() => {
            const r = document.querySelector('input[type="radio"]:not([disabled]):not(:checked)');
            if (r) { const l = r.closest('label') || r.parentElement; if (l) l.click(); else r.click();
                      r.checked = true; r.dispatchEvent(new Event('change', {bubbles:true})); }
        }""")
        await page.wait_for_timeout(600)

    elif re.search(r"invalid amount|minimum.*amount|amount.*minimum|enter.*amount|amount.*required", el):
        logging.info("[ERROR-LOOP] → Fixing: retrying with amount 500...")
        try:
            amt = page.locator("input[type='number'], input[placeholder*='amount' i], input[name*='amount' i]").first
            if await amt.count() > 0:
                await amt.fill("500")
                await page.wait_for_timeout(400)
        except Exception:
            pass

    elif re.search(r"captcha|verify human|verification|slide.*verify|drag.*slider", el):
        logging.info("[ERROR-LOOP] → Fixing: triggering slider solver...")
        await solve_slider_puzzle(page)

    elif re.search(r"utr|reference.*number|transaction.*id|enter.*utr", el):
        logging.info("[ERROR-LOOP] → Fixing: filling UTR field...")
        try:
            utr_input = page.locator("input[placeholder*='utr' i], input[name*='utr' i], input[placeholder*='reference' i]").first
            if await utr_input.count() > 0 and await utr_input.is_visible():
                import time as _time
                utr_val = f"UTR{int(_time.time())}"[-12:]
                await utr_input.fill(utr_val)
                await page.wait_for_timeout(400)
                logging.info(f"[ERROR-LOOP] ✔ Filled UTR: '{utr_val}'")
        except Exception:
            pass

    elif re.search(r"unable to collect|channel.*temporarily|channel.*unable|channel.*disabled|channel.*maintenance|try again later|channel.*busy|channel.*limit|temporarily.*unavailable", el):
        logging.info("[ERROR-LOOP] → Fixing: channel temporarily unavailable. Dismissing dialog...")
        try:
            dismiss_btns = page.locator(
                ".van-dialog__confirm, .van-dialog__cancel, button:has-text('Confirm'), "
                "button:has-text('Cancel'), button:has-text('OK'), button:has-text('Close'), "
                ".van-button:has-text('Confirm'), .van-button:has-text('Cancel')"
            )
            if await dismiss_btns.count() > 0 and await dismiss_btns.first.is_visible():
                await dismiss_btns.first.click(force=True)
                await page.wait_for_timeout(600)
                logging.info("[ERROR-LOOP] ✔ Dismissed channel error dialog.")
        except Exception as e:
            logging.debug(f"[ERROR-LOOP] Dismiss channel dialog error: {e}")

    elif re.search(r"login.*required|session.*expired|please.*login|sign.*in.*again", el):
        logging.info("[ERROR-LOOP] → Fixing: page requires re-login. Flagging in forensic store.")
        if forensic_store is not None:
            forensic_store["session_expired"] = True

    try:
        close_btns = page.locator(
            "[class*='close'], [class*='dismiss'], .van-overlay, button:has-text('OK'), button:has-text('Close')"
        )
        if await close_btns.count() > 0 and await close_btns.first.is_visible():
            await close_btns.first.click(force=True)
            await page.wait_for_timeout(300)
    except Exception:
        pass

    return error_text


async def handle_channel_failure_and_switch(
    page: Page,
    forensic_store: dict = None,
    current_tab_index: int = 0
) -> int:
    """
    Recovers from 'This channel is temporarily unable to collect payments' error dialogs
    by dismissing the popup, switching to the NEXT available payment method category / tab
    (e.g., QR Pay / Online Pay / Now UPI / ARPay), reselecting the deposit amount chip,
    and returning the new active tab index.
    """
    logging.info(f"[CHANNEL-FAILOVER] Recovering from disabled channel (current tab idx: {current_tab_index})...")
    
    # 1. Dismiss any blocking dialog / modal
    try:
        dialog_btns = page.locator(
            ".van-dialog__confirm, .van-dialog__cancel, button:has-text('Confirm'), "
            "button:has-text('Cancel'), button:has-text('OK'), button:has-text('Close'), "
            ".van-button:has-text('Confirm'), .van-button:has-text('Cancel')"
        )
        if await dialog_btns.count() > 0 and await dialog_btns.first.is_visible():
            await dialog_btns.first.click(force=True)
            await page.wait_for_timeout(800)
            logging.info("[CHANNEL-FAILOVER] ✔ Dismissed error modal.")
    except Exception as d_err:
        logging.debug(f"[CHANNEL-FAILOVER] Dialog dismiss note: {d_err}")

    # 2. Find payment method tabs / categories
    try:
        top_payment_tabs = page.locator(
            "[class*='pay-method'] [class*='item'], [class*='payment-item'], "
            ".van-grid-item, [class*='recharge-type'] [class*='item'], "
            "[role='tab']"
        ).filter(
            has_text=re.compile(r"\b(upi|phonepe|paytm|online|innate|arpay|qr|usdt)\b", re.IGNORECASE)
        )
        tab_cnt = await top_payment_tabs.count()
        next_tab_idx = current_tab_index + 1

        if tab_cnt > next_tab_idx:
            target_tab = top_payment_tabs.nth(next_tab_idx)
            if await target_tab.is_visible():
                tab_text = ((await target_tab.inner_text()) or "").strip().replace("\\n", " ")[:40]
                logging.info(f"[CHANNEL-FAILOVER] Switching to alternative payment tab [{next_tab_idx + 1}/{tab_cnt}]: '{tab_text}'")
                await target_tab.scroll_into_view_if_needed()
                await target_tab.click(force=True)
                await page.wait_for_timeout(1000)

                # If sub-channels are displayed, click the first sub-channel
                sub_channels = page.locator(
                    "[class*='payList'] [class*='item'], [class*='channel'] [class*='item'], "
                    "[class*='channel-item'], .van-radio, [role='radio']"
                )
                if await sub_channels.count() > 0 and await sub_channels.first.is_visible():
                    sub_txt = ((await sub_channels.first.inner_text()) or "").strip()[:40]
                    logging.info(f"[CHANNEL-FAILOVER] Selecting sub-channel option: '{sub_txt}'")
                    await sub_channels.first.click(force=True)
                    await page.wait_for_timeout(600)

                # Reselect quick deposit amount chip (₹500 / ₹1000)
                amount_buttons = page.locator("button, a, [role='button'], span, div, .van-tag, .van-button").filter(
                    has_text=re.compile(r"^\s*([+₹]?\s*(?:500|1[,.]?000|5[,.]?000)|(?:500|1000|5000))\s*$", re.IGNORECASE)
                )
                if await amount_buttons.count() > 0:
                    for ab_i in range(min(await amount_buttons.count(), 3)):
                        ab = amount_buttons.nth(ab_i)
                        if await ab.is_visible():
                            await ab.click(force=True)
                            await page.wait_for_timeout(500)
                            break

                return next_tab_idx
    except Exception as sw_err:
        logging.warning(f"[CHANNEL-FAILOVER] Channel switch error: {sw_err}")

    return -1


async def wait_with_stuck_detection(
    page: Page,
    timeout_ms: int = 8000,
    action_name: str = "action",
    forensic_store: dict = None
) -> str:
    """
    LEVEL 3 — Stuck Detector.
    """
    prev_len = await page.evaluate("() => document.body ? document.body.innerHTML.length : 0")
    url_before = page.url
    elapsed = 0
    poll_interval = 500

    logging.info(f"[STUCK-DETECT] Monitoring DOM after '{action_name}' (timeout={timeout_ms}ms)...")

    while elapsed < timeout_ms:
        await page.wait_for_timeout(poll_interval)
        elapsed += poll_interval

        try:
            curr_len = await page.evaluate("() => document.body ? document.body.innerHTML.length : 0")
            curr_url = page.url
        except Exception:
            continue

        # Check if a new tab / popup opened
        try:
            if hasattr(page, 'context') and page.context and len(page.context.pages) > 1:
                latest_p = page.context.pages[-1]
                if latest_p != page and not latest_p.is_closed():
                    logging.info(f"[STUCK-DETECT] ✔ New tab/popup detected ('{latest_p.url}'). Bringing to front...")
                    await latest_p.bring_to_front()
                    return "changed"
        except Exception:
            pass

        if curr_url != url_before:
            logging.info(f"[STUCK-DETECT] ✔ URL changed after {elapsed}ms → action succeeded.")
            return "changed"
        if abs(curr_len - prev_len) > 200:
            logging.info(f"[STUCK-DETECT] ✔ DOM changed (+{curr_len - prev_len} chars) after {elapsed}ms.")
            return "changed"
        prev_len = curr_len

    logging.warning(f"[STUCK-DETECT] 🚨 STUCK after '{action_name}' — DOM unchanged for {timeout_ms}ms. Attempting recovery...")

    if forensic_store is not None:
        stuck_log = forensic_store.setdefault("stuck_events", [])
        stuck_log.append({"action": action_name, "url": page.url, "timeout_ms": timeout_ms})

    recovery_applied = False

    err = await read_and_fix_validation_errors(page, forensic_store)
    if err:
        logging.info(f"[STUCK-DETECT] Recovery 1: Found and attempted to fix error: '{err[:100]}'")
        recovery_applied = True
        await page.wait_for_timeout(800)

    audit_fixes = await audit_form_before_submit(page, forensic_store)
    if audit_fixes:
        logging.info(f"[STUCK-DETECT] Recovery 2: Form audit fixed {len(audit_fixes)} issue(s).")
        recovery_applied = True
        await page.wait_for_timeout(500)

    try:
        await page.evaluate("window.scrollBy({ top: 200, behavior: 'smooth' })")
        await page.wait_for_timeout(600)
        await page.evaluate("window.scrollBy({ top: -200, behavior: 'smooth' })")
        await page.wait_for_timeout(400)
    except Exception:
        pass

    try:
        overlay_closers = page.locator(
            "[class*='overlay'] button, [class*='modal'] [class*='close'], "
            ".van-overlay, [class*='popup'] [class*='close'], button:has-text('×'), button:has-text('✕'), "
            ".van-dialog__confirm, .van-dialog__cancel, button:has-text('Confirm'), button:has-text('Cancel')"
        )
        if await overlay_closers.count() > 0 and await overlay_closers.first.is_visible():
            await overlay_closers.first.click(force=True)
            logging.info("[STUCK-DETECT] Recovery 4: Dismissed blocking overlay / modal.")
            await page.wait_for_timeout(500)
            recovery_applied = True
    except Exception:
        pass

    if recovery_applied:
        logging.info("[STUCK-DETECT] Recovery steps applied. Returning 'recovered'.")
        return "recovered"

    logging.warning("[STUCK-DETECT] No recovery possible. Returning 'stuck'. Crawler will continue to next phase.")
    return "stuck"


UPI_HANDLE_BANK_MAP = {
    "ybl": ("YES Bank", "PhonePe"),
    "ibl": ("ICICI Bank", "PhonePe"),
    "axl": ("Axis Bank", "PhonePe"),
    "ptyes": ("YES Bank", "Paytm"),
    "pthdfc": ("HDFC Bank", "Paytm"),
    "ptaxis": ("Axis Bank", "Paytm"),
    "ptsbi": ("State Bank of India", "Paytm"),
    "pty": ("Paytm Payments Bank", "Paytm"),
    "paytm": ("Paytm Payments Bank", "Paytm"),
    "okhdfcbank": ("HDFC Bank", "Google Pay"),
    "okaxis": ("Axis Bank", "Google Pay"),
    "okicici": ("ICICI Bank", "Google Pay"),
    "oksbi": ("State Bank of India", "Google Pay"),
    "upi": ("NPCI Default", "BHIM"),
    "jkb": ("Jammu & Kashmir Bank", "JKB UPI"),
    "mbkns": ("Mobikwik / New NBS", "MobiKwik"),
    "idbi": ("IDBI Bank", "IDBI UPI"),
    "sbi": ("State Bank of India", "SBI Yono"),
    "kotak": ("Kotak Mahindra Bank", "Kotak"),
    "barodampay": ("Bank of Baroda", "BoB"),
    "pnb": ("Punjab National Bank", "PNB One"),
    "cnrb": ("Canara Bank", "Canara ai1"),
    "unionbank": ("Union Bank of India", "Vyom"),
    "indus": ("IndusInd Bank", "IndusMobile"),
    "federal": ("Federal Bank", "FedMobile"),
    "rbl": ("RBL Bank", "RBL MoBank"),
    "aubank": ("AU Small Finance Bank", "AU 0101"),
    "equitas": ("Equitas Small Finance Bank", "Equitas"),
    "fbl": ("Federal Bank", "Fi Money"),
    "jupiteraxis": ("Axis Bank", "Jupiter"),
    "slice": ("North East Small Finance Bank", "Slice"),
}


def resolve_sponsoring_bank(vpa: str) -> tuple:
    """Returns (Bank Name, PSP Name) for an Indian UPI VPA."""
    if not vpa or "@" not in vpa:
        return ("Unknown / Unresolved", "Generic UPI")
    handle = vpa.split("@")[-1].lower().strip()
    return UPI_HANDLE_BANK_MAP.get(handle, (f"PSP Handle (@{handle})", "UPI Network"))


def _parse_upi_intent_string(intent_str: str) -> dict:
    """Extracts pa (VPA), pn (payee name), amount, mc (MCC), tid, tr, and bank details from raw upi://pay URI."""
    if not intent_str or "upi://" not in intent_str:
        return {}
    try:
        q_part = intent_str.split("?", 1)[1] if "?" in intent_str else intent_str
        params = parse_qs(q_part)
        pa = params.get("pa", [None])[0]
        pn = params.get("pn", [None])[0]
        am = params.get("am", [None])[0]
        mc = params.get("mc", [None])[0]
        tid = params.get("tid", [None])[0]
        tr = params.get("tr", [None])[0]
        tn = params.get("tn", [None])[0]
        mode = params.get("mode", [None])[0]
        orgid = params.get("orgid", [None])[0]
        sign = params.get("sign", [None])[0]

        clean_vpa = unquote(pa).strip() if pa else None
        bank_name, psp_name = resolve_sponsoring_bank(clean_vpa) if clean_vpa else ("Unknown", "UPI")

        return {
            "vpa": clean_vpa,
            "payee_name": unquote(pn).strip() if pn else None,
            "amount": unquote(am).strip() if am else None,
            "mcc": unquote(mc).strip() if mc else None,
            "tid": unquote(tid).strip() if tid else None,
            "tr": unquote(tr).strip() if tr else None,
            "tn": unquote(tn).strip() if tn else None,
            "mode": unquote(mode).strip() if mode else None,
            "orgid": unquote(orgid).strip() if orgid else None,
            "sign": unquote(sign).strip() if sign else None,
            "sponsoring_bank": bank_name,
            "psp": psp_name
        }
    except Exception:
        return {}


def parse_payment_payload_for_record(payload, url: str, method: str = "POST", status: int = 200, phase: str = "Cashier Traversal", action: str = "Payment API Call") -> dict:
    """Extracts merchant order ID, transaction ID, VPA, beneficiary name, URLs, and intents from payment API JSON."""
    res_str = json.dumps(payload) if isinstance(payload, (dict, list)) else str(payload)
    order_id = ""
    txn_id = ""
    vpa = ""
    beneficiary_name = ""
    raw_intent = ""
    cashier_url = ""
    mcc = ""
    amount_str = ""

    if isinstance(payload, dict):
        data = payload.get("data") if isinstance(payload.get("data"), dict) else payload
        order_id = str(data.get("merchantOrderNo") or data.get("orderId") or data.get("arbBuyOrderNo") or data.get("order_id") or data.get("order") or "")
        txn_id = str(data.get("txnId") or data.get("tradeNo") or data.get("thirdPayOrderNo") or data.get("oid") or data.get("transaction_id") or "")
        vpa = str(data.get("vpaAddress") or data.get("upiId") or data.get("vpa") or data.get("upi") or "")
        beneficiary_name = str(data.get("payeeName") or data.get("userName") or data.get("accountName") or data.get("beneficiary") or "")
        raw_intent = str(data.get("upiLink") or data.get("intentUrl") or data.get("qrCode") or "")
        cashier_url = str(data.get("payUrl") or data.get("pay_url") or data.get("targetUrl") or data.get("url") or "")
        amount_str = str(data.get("amount") or data.get("orderAmount") or data.get("rechargeAmount") or "")

    if not cashier_url:
        found_urls = _deep_find_urls(payload)
        if found_urls:
            cashier_url = found_urls[0]

    if "upi://" in res_str and not raw_intent:
        intent_match = re.search(r'(upi://pay\?[^\s"\'\\]+)', res_str)
        if intent_match:
            raw_intent = intent_match.group(1)

    if raw_intent:
        intent_dict = _parse_upi_intent_string(raw_intent)
        if intent_dict.get("vpa") and not vpa:
            vpa = intent_dict["vpa"]
        if intent_dict.get("payee_name") and not beneficiary_name:
            beneficiary_name = intent_dict["payee_name"]
        if intent_dict.get("mcc"):
            mcc = intent_dict["mcc"]
        if intent_dict.get("amount") and not amount_str:
            amount_str = intent_dict["amount"]
        if intent_dict.get("tid") and not txn_id:
            txn_id = intent_dict["tid"]

    if not vpa:
        upi_match = re.search(r'([a-zA-Z0-9.\-_]+@[a-zA-Z0-9]+)', res_str)
        if upi_match:
            cand = upi_match.group(1)
            if not any(x in cand.lower() for x in ["example.com", "@vite", "@webpack", "@types", "@babel"]):
                vpa = cand

    payment_methods = ""
    recharge_slabs = ""
    gateway_status = ""

    if isinstance(payload, dict):
        # Extract methods if present
        if "methods" in payload and isinstance(payload["methods"], list):
            meth_names = [m.get("name") or m.get("label") or str(m.get("id")) for m in payload["methods"] if isinstance(m, dict)]
            if meth_names:
                payment_methods = ", ".join(meth_names[:4])
        # Extract slabs or amounts
        if "net" in payload and isinstance(payload["net"], dict) and "amounts" in payload["net"]:
            amts = payload["net"].get("amounts")
            if isinstance(amts, list):
                recharge_slabs = ", ".join(str(a) for a in amts[:6])
        if "error_message" in payload and payload["error_message"]:
            gateway_status = str(payload["error_message"])
        elif "msg" in payload and payload["msg"] and str(payload["msg"]).lower() != "success":
            gateway_status = str(payload["msg"])

        # Check list inside data for recharge slabs
        if isinstance(payload.get("data"), list):
            amts = [str(int(item.get("rechargeAmount", 0))) for item in payload["data"] if isinstance(item, dict) and item.get("rechargeAmount")]
            if amts:
                recharge_slabs = ", ".join(amts[:6])

    bank_name, psp_name = resolve_sponsoring_bank(vpa) if vpa else ("Unknown", "UPI")

    aggregator_host = ""
    target_for_host = cashier_url or url
    if target_for_host and "://" in target_for_host:
        try:
            aggregator_host = urlparse(target_for_host).netloc
        except Exception:
            pass

    return {
        "phase": phase,
        "action_trigger": action,
        "endpoint_url": url,
        "method": method,
        "status": status,
        "merchant_order_id": order_id if order_id not in ("None", "") else "",
        "gateway_txn_id": txn_id if txn_id not in ("None", "") else "",
        "payee_vpa": vpa if vpa not in ("None", "") else "",
        "beneficiary_name": beneficiary_name if beneficiary_name not in ("None", "") else "",
        "sponsoring_bank": bank_name,
        "psp": psp_name,
        "mcc": mcc,
        "amount": amount_str,
        "aggregator_host": aggregator_host,
        "cashier_url": cashier_url if cashier_url not in ("None", "") else "",
        "raw_upi_intent": raw_intent if raw_intent not in ("None", "") else "",
        "payment_methods": payment_methods,
        "recharge_slabs": recharge_slabs,
        "gateway_status": gateway_status,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    }


def _deep_find_urls(obj) -> list:
    """Recursively extracts HTTP URLs from arbitrary nested JSON payloads."""
    urls = []
    if isinstance(obj, dict):
        for _, v in obj.items():
            if isinstance(v, (dict, list)):
                urls.extend(_deep_find_urls(v))
            elif isinstance(v, str) and v.startswith("http") and not any(x in v for x in [".png", ".jpg", ".svg", ".css", ".js", ".woff"]):
                urls.append(v)
    elif isinstance(obj, list):
        for item in obj:
            urls.extend(_deep_find_urls(item))
    return urls


async def resolve_order_cancellation_hurdle(page: Page) -> bool:
    """
    Solves 3-step order cancellation popups (e.g. Vant UI .van-dialog on WinAdda, 51Game, DMFirst)
    where an uncompleted previous order blocks new deposit channel selection.
    """
    try:
        content = (await page.content()).lower()
        if not any(k in content for k in ["order not completed", "cancel transaction", "want to use another payment method", "cancel order", "cancel this order"]):
            return False

        logging.info("[CASHIER] Order cancellation hurdle detected. Resolving 3-step sequence...")

        # Step 1: Click "Cancel order" link
        step1_target = page.locator("text=/Cancel\\s*order/i").last
        if await step1_target.count() > 0 and await step1_target.is_visible():
            logging.info("[CASHIER] Step 1: Clicking 'Cancel order'...")
            await step1_target.scroll_into_view_if_needed()
            await step1_target.click(force=True)
            await page.wait_for_timeout(1000)
        else:
            embedded = page.locator("*:has-text('cancel this order')").last
            if await embedded.count() > 0 and await embedded.is_visible():
                box = await embedded.bounding_box()
                if box:
                    target_x = box["x"] + box["width"] - 45
                    target_y = box["y"] + (box["height"] / 2)
                    await page.mouse.click(target_x, target_y)
                    await page.wait_for_timeout(1000)

        # Step 2: Select Reason & Click "Confirm Cancellation"
        reason_loc = page.locator("text=/Want to use another payment method/i").first
        if not (await reason_loc.count() > 0 and await reason_loc.is_visible()):
            reason_loc = page.locator("text=/continue payment/i").first

        if await reason_loc.count() > 0 and await reason_loc.is_visible():
            logging.info("[CASHIER] Step 2: Selecting cancellation reason...")
            await reason_loc.scroll_into_view_if_needed()
            await reason_loc.click(force=True)
            await page.wait_for_timeout(600)

        sheet_confirm = page.locator("button:has-text('Confirm Cancellation'), div:text-is('Confirm Cancellation')").last
        if await sheet_confirm.count() > 0 and await sheet_confirm.is_visible():
            logging.info("[CASHIER] Step 2: Clicking bottom sheet 'Confirm Cancellation'...")
            await sheet_confirm.scroll_into_view_if_needed()
            await sheet_confirm.click(force=True)
            await page.wait_for_timeout(1000)

        # Step 3: Confirm in secondary alert
        alert_confirm = page.locator(".van-dialog, [role='dialog']").locator("button:has-text('Confirm Cancellation'), div:text-is('Confirm Cancellation')").first
        if not (await alert_confirm.count() > 0 and await alert_confirm.is_visible()):
            alert_confirm = page.locator("text=/Confirm Cancellation/i").last

        if await alert_confirm.count() > 0 and await alert_confirm.is_visible():
            logging.info("[CASHIER] Step 3: Clicking final 'Confirm Cancellation' dialog button...")
            await alert_confirm.scroll_into_view_if_needed()
            await alert_confirm.click(force=True)
            await page.wait_for_timeout(1000)

        logging.info("[CASHIER] Successfully cleared order cancellation popups.")
        return True
    except Exception as e:
        logging.debug(f"[CASHIER] Notice while resolving cancellation hurdle: {e}")
        return False


async def _dispatch_3_channel_click(el, page: Page):
    """
    Executes 3-channel redundant dispatch per .agents/rules/multi_channel_submit_events.md:
    1. Direct CDP Force Click
    2. Full lifecycle Pointer/Mouse events via DOM
    3. Coordinate Bounding-Box Mouse Click
    """
    try:
        await el.click(force=True, timeout=2000)
    except Exception:
        pass
    try:
        await page.evaluate("""(btn) => {
            if (btn) {
                btn.removeAttribute('disabled');
                ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                    btn.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                });
                btn.click();
            }
        }""", await el.element_handle())
    except Exception:
        pass
    try:
        box = await el.bounding_box()
        if box:
            await page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
    except Exception:
        pass


async def resolve_deposit_voucher_and_wallet_picker(
    page: Page,
    forensic_store: dict = None,
    txn_tracker: dict = None
) -> bool:
    """
    Level 4 Fallback: Detects and interacts with intermediary Deposit Voucher / KYC Self-Confirmation /
    Wallet Selection sheets (e.g. ArbPay, ARPay, Lottery7, 91Club, WinAdda, DMFirst).
    Strictly state-aware per .agents/rules/custom_radio_button_stability.md and crawler_regressions.md.
    Only triggers when explicit voucher/KYC modal phrasing is present; never on standard cashier tabs.
    """
    try:
        content = (await page.content()).lower()

        # Check 1: If "Order not completed" hurdle is on screen with "Submit deposit voucher"
        if "order not completed" in content and any(k in content for k in ["submit deposit voucher", "did not fill in the utr", "cancel order"]):
            logging.info("[CASHIER-FALLBACK] 'Order not completed' dialog detected. Checking action options...")
            voucher_btn = page.locator(
                "button:has-text('Submit deposit voucher'), a:has-text('Submit deposit voucher'), "
                "div:has-text('Submit deposit voucher'), text=/Submit\\s*deposit\\s*voucher/i"
            ).first
            if await voucher_btn.count() > 0 and await voucher_btn.is_visible():
                logging.info("[CASHIER-FALLBACK] Clicking 'Submit deposit voucher' via 3-channel dispatch...")
                if txn_tracker:
                    txn_tracker["action"] = "Clicked 'Submit deposit voucher' on uncompleted order dialog"
                await voucher_btn.scroll_into_view_if_needed()
                await _dispatch_3_channel_click(voucher_btn, page)
                await page.wait_for_timeout(1500)
                content = (await page.content()).lower()

        # Check 2: Strict state verification (custom_radio_button_stability.md):
        # Require EXPLICIT modal phrases for KYC/voucher sheets — never match generic static text
        wallet_indicators = [
            "select the wallet you use to pay",
            "submit deposit voucher",
            "kyc self-confirmation",
            "wallets for kyc",
            "wallets for payment transfer",
            "please select the wallet you use",
            "self-confirmation of account",
            "connection through otp"
        ]

        if not any(ind in content for ind in wallet_indicators):
            return False

        logging.info("[CASHIER-FALLBACK] Confirmed KYC / Deposit Voucher intermediary sheet present! Scanning available wallets...")

        if txn_tracker:
            txn_tracker["phase"] = "Wallet Selection"
            txn_tracker["action"] = "Selecting payment wallet in Deposit Voucher KYC sheet"

        # List of priority wallets in descending order
        # PhonePe & Paytm are the primary real-money UPI gateways on ArbPay/Lottery7
        wallet_targets = [
            ("PhonePe", re.compile(r"^\s*phonepe\s*$", re.IGNORECASE), re.compile(r"phonepe", re.IGNORECASE)),
            ("Paytm", re.compile(r"^\s*paytm\s*$", re.IGNORECASE), re.compile(r"paytm", re.IGNORECASE)),
            ("Google Pay", re.compile(r"^\s*(google\s*pay|gpay)\s*$", re.IGNORECASE), re.compile(r"(google\s*pay|gpay)", re.IGNORECASE)),
            ("Supermoney", re.compile(r"^\s*supermoney\s*$", re.IGNORECASE), re.compile(r"supermoney", re.IGNORECASE)),
            ("FreeCharge", re.compile(r"^\s*freecharge\s*$", re.IGNORECASE), re.compile(r"freecharge", re.IGNORECASE)),
            ("Mobikwik", re.compile(r"^\s*mobikwik\s*$", re.IGNORECASE), re.compile(r"mobikwik", re.IGNORECASE)),
            ("Slice", re.compile(r"^\s*slice\s*$", re.IGNORECASE), re.compile(r"slice", re.IGNORECASE)),
            ("Navi", re.compile(r"^\s*navi\s*$", re.IGNORECASE), re.compile(r"navi", re.IGNORECASE)),
            ("MoneyView", re.compile(r"^\s*money\s*view\s*$", re.IGNORECASE), re.compile(r"money\s*view", re.IGNORECASE)),
        ]

        wallet_clicked = False
        selected_wallet_name = ""

        for w_name, w_exact_regex, w_fuzzy_regex in wallet_targets:
            w_locs = page.locator(
                ".van-cell, [class*='cell'], [class*='item'], [class*='wallet'], li, div, button, span"
            ).filter(has_text=w_fuzzy_regex)

            count = await w_locs.count()
            if count > 0:
                for i in range(count):
                    w_el = w_locs.nth(i)
                    if await w_el.is_visible():
                        txt = ((await w_el.inner_text()) or "").strip()
                        # Avoid giant containers, only target concise items
                        if len(txt) <= 60 and not any(k in txt.lower() for k in ["only supports", "connection through otp", "arrival"]):
                            logging.info(f"[CASHIER-FALLBACK] ✔ Found wallet target '{w_name}' (text: '{txt}'). Clicking via 3-channel dispatch...")
                            selected_wallet_name = w_name
                            await w_el.scroll_into_view_if_needed()
                            await page.wait_for_timeout(300)
                            await _dispatch_3_channel_click(w_el, page)
                            wallet_clicked = True
                            break
            if wallet_clicked:
                break

        # Fallback via direct JS click if locator missed
        if not wallet_clicked:
            js_res = await page.evaluate(r"""() => {
                const targets = ['phonepe', 'paytm', 'supermoney', 'freecharge', 'mobikwik', 'money view', 'moneyview'];
                const all = [...document.querySelectorAll('div, span, li, p, button, a')].filter(el => {
                    if (el.offsetWidth <= 0 || el.offsetHeight <= 0) return false;
                    const t = (el.innerText || '').trim();
                    if (!t || t.length > 50) return false;
                    if (t.toLowerCase().includes('supports') || t.toLowerCase().includes('otp') || t.toLowerCase().includes('arrival')) return false;
                    return targets.some(target => t.toLowerCase().includes(target));
                });
                if (all.length > 0) {
                    const targetEl = all[0];
                    targetEl.scrollIntoView({ behavior: 'smooth', block: 'center' });
                    ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click'].forEach(evt => {
                        targetEl.dispatchEvent(new MouseEvent(evt, { bubbles: true, cancelable: true, view: window }));
                    });
                    targetEl.click();
                    return targetEl.innerText.trim();
                }
                return null;
            }""")
            if js_res:
                selected_wallet_name = js_res
                wallet_clicked = True
                logging.info(f"[CASHIER-FALLBACK] ✔ JS fallback clicked wallet element: '{js_res}'")

        if wallet_clicked:
            logging.info(f"[CASHIER-FALLBACK] ✔ Selected wallet '{selected_wallet_name}'. Updating forensics and awaiting next step...")
            if forensic_store is not None:
                chans = forensic_store.setdefault("deposit_channels", [])
                entry = f"Selected Wallet: {selected_wallet_name}"
                if entry not in chans:
                    chans.append(entry)
            if txn_tracker:
                txn_tracker["action"] = f"Selected wallet '{selected_wallet_name}' in KYC sheet"

            await page.wait_for_timeout(1500)

            # Check if there is a secondary action/submit button below or on screen
            try:
                await page.evaluate("window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' })")
                await page.wait_for_timeout(500)
            except Exception:
                pass

            proceed_selectors = [
                "button:has-text('Submit')", "button:has-text('Confirm')", "button:has-text('Next')",
                "button:has-text('Proceed')", "button:has-text('Pay')", "button:has-text('Continue')",
                "button:has-text('Go to pay')", "button:has-text('Understood')",
                ".van-button--primary", ".van-button:has-text('Confirm')", ".van-button:has-text('Submit')",
                "div:has-text('Next')", "div:has-text('Confirm')", "div:has-text('Submit')"
            ]

            for p_sel in proceed_selectors:
                p_loc = page.locator(p_sel).last
                if await p_loc.count() > 0 and await p_loc.is_visible():
                    p_txt = ((await p_loc.inner_text()) or "").strip()
                    if len(p_txt) < 30 and not any(skip in p_txt.lower() for skip in ["cancel", "close", "history"]):
                        logging.info(f"[CASHIER-FALLBACK] Clicking secondary proceed button '{p_txt}' ({p_sel}) via 3-channel dispatch...")
                        await p_loc.scroll_into_view_if_needed()
                        await _dispatch_3_channel_click(p_loc, page)
                        await page.wait_for_timeout(1500)
                        break

            # Check if a new tab or window was triggered by clicking the wallet (e.g. gateway link)
            if hasattr(page, 'context') and page.context:
                pages = page.context.pages
                if len(pages) > 1:
                    newest = pages[-1]
                    if newest != page and not newest.is_closed():
                        logging.info(f"[CASHIER-FALLBACK] ✔ New payment gateway tab detected: '{newest.url}'. Bringing to front...")
                        await newest.bring_to_front()
                        await page.wait_for_timeout(2000)

            return True

        return False
    except Exception as e:
        logging.debug(f"[CASHIER-FALLBACK] Notice in resolve_deposit_voucher_and_wallet_picker: {e}")
        return False


async def phase_4_financial_execution(page: Page, state_callback=None, creds: dict = None, otp_callback=None, forensic_store: dict = None):
    """
    Critical Phase: 4-Hub Universal Multilingual Cashier Navigator.
    Handles direct buttons, bottom navbars (Account/Wallet), side drawers, and SPA routes
    with support for English, Hindi, Chinese, Vietnamese, Russian, and Portuguese.
    """
    logging.info("Phase 4: Financial Execution (4-Hub Cashier & QR Hunt)...")
    if state_callback:
        state_callback("current_phase", "financial")

    if forensic_store is None:
        forensic_store = {}
    network_endpoints = forensic_store.setdefault("network_endpoints", [])
    payment_apis = forensic_store.setdefault("payment_apis", [])

    txn_tracker = {
        "phase": "Gateway Discovery",
        "action": "Initiating Cashier Navigation (Deposit Search)",
        "channel": "",
        "amount": "500",
    }
    seen_endpoint_signatures = set()

    async def handle_response(response):
        try:
            r_url = response.url.lower()
            fin_keywords = [
                "pay", "order", "deposit", "cashier", "upi", "checkout",
                "recharge", "wallet", "gateway", "thirdpay", "trade",
                "createrechargeorder", "getpayurl", "querylink", "payinfo", "vpa"
            ]
            if not any(k in r_url for k in fin_keywords):
                return

            ct = response.headers.get("content-type", "").lower()
            if "application/json" not in ct and "text/json" not in ct and "text/plain" not in ct:
                return

            try:
                payload = await response.json()
            except Exception:
                return

            if not payload or not isinstance(payload, (dict, list)):
                return

            record = parse_payment_payload_for_record(
                payload,
                response.url,
                method=response.request.method,
                status=response.status,
                phase=txn_tracker.get("phase", "Gateway Discovery"),
                action=txn_tracker.get("action", "Cashier interaction")
            )

            order_id = record.get("merchant_order_id", "")
            vpa = record.get("payee_vpa", "")

            sig = (response.url, response.request.method, order_id or vpa or "")
            if sig in seen_endpoint_signatures and not (order_id or vpa):
                return
            seen_endpoint_signatures.add(sig)

            network_endpoints.append(record)
            payment_apis.append({"url": response.url, "data": payload, "status": response.status, "method": response.request.method})

            if vpa:
                vpas = forensic_store.setdefault("captured_vpas", [])
                if vpa not in vpas:
                    vpas.append(vpa)
                logging.info(f"✔ [NETWORK-SNIFFER] Captured Payee VPA: '{vpa}' from endpoint '{response.url[:60]}'")
            if order_id:
                logging.info(f"✔ [NETWORK-SNIFFER] Captured Order ID: '{order_id}' from endpoint '{response.url[:60]}'")

        except Exception as resp_err:
            logging.debug(f"[NETWORK-SNIFFER] Parse notice: {resp_err}")

    page.on("response", handle_response)
    if hasattr(page, 'context') and page.context:
        def on_new_page(new_p):
            new_p.on("response", handle_response)
        page.context.on("page", on_new_page)

    await close_popups(page)
    if creds:
        await check_and_handle_in_crawl_login(page, creds, otp_callback)

    try:
        # Pre-cashier sweep: dismiss any post-login modals, agent announcements, or app-download banners
        for _ in range(3):
            await close_popups(page)
            await dismiss_role_dialogs(page)
            await page.wait_for_timeout(350)

        # Negative keywords to avoid clicking transaction histories, logs, or turnover statements
        negative_kws = [
            "turnover", "history", "statement", "record", "log", "detail",
            "रिकॉर्ड", "इतिहास", "विवरण", "记录", "明细", "lịch sử", "история", "histórico", "historial"
        ]

        def is_safe_action_text(txt: str) -> bool:
            if not txt:
                return True
            low = txt.lower()
            return not any(neg in low for neg in negative_kws)

        cashier_reached = False

        # =========================================================================
        # HUB 1: Direct On-Screen Deposit / Recharge Button Sweep (Multilingual)
        # =========================================================================
        logging.info("[CASHIER-HUB-1] Scanning on-screen direct deposit triggers...")
        primary_deposit_selectors = [
            # Exchange & Sportsbook Direct Selectors (Powerplay, SkyExchange, Lotus365, BigBull)
            "button:has-text('Deposit Now')", "a:has-text('Deposit Now')", "div:has-text('Deposit Now')",
            "button:has-text('DEPOSIT NOW')", "a:has-text('DEPOSIT NOW')", "div:has-text('DEPOSIT NOW')",
            ".header-deposit", "[class*='header'] [class*='deposit' i]",
            "a.deposit_btn", ".wallet_header a", ".depo-and-wdrl-sec a",
            "li.wallet_header a", "a.deposit_btn span",
            # English
            "button:has-text('DEPOSIT')", "button:has-text('Deposit')",
            "a:has-text('DEPOSIT')", "a:has-text('Deposit')",
            "div:has-text('DEPOSIT')", "div:has-text('Deposit')",
            "span:has-text('DEPOSIT')", "span:has-text('Deposit')",
            "div:text-is('Deposit')", "div:text-is('DEPOSIT')", "div[class*='cursor-pointer']:has-text('Deposit')",
            "[role='button']:has-text('DEPOSIT')", "[role='button']:has-text('Deposit')",
            "a[href*='deposit' i]", "button[onclick*='deposit' i]",
            ".deposit-btn", ".btn-deposit", "button.deposit", "a.deposit",
            ".van-button:has-text('Deposit')", "button:has-text('Recharge')", "a:has-text('Recharge')",
            "[role='button']:has-text('Recharge')", "button:has-text('Add Money')",
            "a:has-text('Add Money')", "button:has-text('Cashier')", "a:has-text('Cashier')",
            "button:has-text('Top Up')", "a:has-text('Top Up')", "button:has-text('Add Funds')",
            
            # Hindi
            "button:has-text('जमा')", "a:has-text('जमा')", "[role='button']:has-text('जमा')",
            "button:has-text('पैसे जोड़ें')", "a:has-text('पैसे जोड़ें')",
            "button:has-text('रिचार्ज')", "a:has-text('रिचार्ज')",
            "button:has-text('कैशियर')", "a:has-text('कैशियर')",
            
            # Chinese (White-label templates)
            ".van-button:has-text('充值')", "button:has-text('充值')", "a:has-text('充值')",
            "[role='button']:has-text('充值')", "button:has-text('存款')", "a:has-text('存款')",
            "button:has-text('入金')", "a:has-text('入金')",
            
            # Vietnamese / Russian / Portuguese / Spanish
            "button:has-text('Nạp tiền')", "a:has-text('Nạp tiền')",
            "button:has-text('Пополнить')", "a:has-text('Пополнить')",
            "button:has-text('Depositar')", "a:has-text('Depositar')",
            "button:has-text('Recarga')", "a:has-text('Recarga')"
        ]

        for d_sel in primary_deposit_selectors:
            try:
                locs = page.locator(d_sel)
                count = await locs.count()
                for i in range(count):
                    loc = locs.nth(i)
                    if await loc.is_visible():
                        text_peek = ((await loc.inner_text()) or "").strip()
                        # Strictly ignore overly broad container elements and unsafe ledger/statement items
                        if len(text_peek) > 40 or not is_safe_action_text(text_peek):
                            continue
                        # Check if a blocking modal overlay is covering the screen
                        is_blocked = await page.evaluate("""() => {
                            const ov = document.querySelector('.ui-overlay, .isShowFrostedGlassEffect, .van-overlay, .modal-backdrop, .wg-fixed-no-desktop');
                            return Boolean(ov && ov.offsetWidth > 0 && ov.offsetHeight > 0);
                        }""")
                        if is_blocked:
                            logging.info("[CASHIER-HUB-1] Blocking overlay detected before Deposit click. Dismissing...")
                            await close_popups(page)
                            await dismiss_role_dialogs(page)
                            await page.wait_for_timeout(500)

                        logging.info(f"[CASHIER-HUB-1] ✔ Found direct Deposit element ({d_sel}: '{text_peek}')! Clicking...")
                        txn_tracker["phase"] = "Gateway Discovery"
                        txn_tracker["action"] = f"Triggered Deposit navigation button ('{text_peek}')"
                        await loc.scroll_into_view_if_needed()
                        await page.wait_for_timeout(400)
                        await loc.click(force=True)
                        await page.wait_for_timeout(1800)

                        # Dismiss any subsequent popup/banner that triggered upon clicking
                        await close_popups(page)
                        await dismiss_role_dialogs(page)

                        cashier_reached = True
                        break
                if cashier_reached:
                    break
            except Exception as h1_err:
                logging.debug(f"[CASHIER-HUB-1] Selector check error: {h1_err}")

        # Regex leaf locator fallback for direct deposit
        if not cashier_reached:
            try:
                deposit_regex = re.compile(
                    r"^\s*(deposit|recharge|cashier|add money|top up|add funds|"
                    r"जमा|पैसे जोड़ें|रिचार्ज|कैशियर|"
                    r"充值|存款|入金|"
                    r"nạp tiền|пополнить|depositar|recarga)\s*$",
                    re.IGNORECASE
                )
                leaf_locators = page.locator("button, a, [role='button'], span, p, div.van-button").filter(
                    has_text=deposit_regex
                )
                count = await leaf_locators.count()
                for i in range(count):
                    loc = leaf_locators.nth(i)
                    if await loc.is_visible():
                        t = ((await loc.inner_text()) or "").strip()
                        if not is_safe_action_text(t):
                            continue
                        logging.info(f"[CASHIER-HUB-1] ✔ Found exact leaf Deposit element ('{t}')! Clicking...")
                        txn_tracker["phase"] = "Gateway Discovery"
                        txn_tracker["action"] = f"Triggered Deposit leaf button ('{t}')"
                        await loc.scroll_into_view_if_needed()
                        await loc.click(force=True)
                        await page.wait_for_timeout(2000)
                        cashier_reached = True
                        break
            except Exception as leaf_err:
                logging.debug(f"[CASHIER-HUB-1] Leaf sweep error: {leaf_err}")

        # =========================================================================
        # HUB 2: Bottom Navbar Sweep (Account / Wallet / Mine -> Inner Deposit)
        # Specifically handles RajaLucky / 91Club / Daman / Indian Color-Prediction Apps
        # =========================================================================
        if not cashier_reached:
            logging.info("[CASHIER-HUB-2] Direct button not found. Checking Bottom Navbar (Wallet / Account / Mine)...")
            try:
                # 1. First priority in Bottom Nav: Wallet Tab
                wallet_nav_selectors = [
                    "a:has-text('Wallet')", "button:has-text('Wallet')", "[role='button']:has-text('Wallet')",
                    ".van-tabbar-item:has-text('Wallet')", "[class*='tabbar']:has-text('Wallet')",
                    "a:has-text('वॉलेट')", "button:has-text('वॉलेट')", "a:has-text('बटुआ')",
                    "a:has-text('钱包')", "button:has-text('钱包')", ".van-tabbar-item:has-text('钱包')",
                    "a:has-text('Ví')", "button:has-text('Ví tiền')", "a:has-text('Кошелек')", "a:has-text('Carteira')"
                ]

                clicked_bottom_nav = False
                for w_sel in wallet_nav_selectors:
                    w_locs = page.locator(w_sel)
                    if await w_locs.count() > 0:
                        for idx in range(await w_locs.count()):
                            w_target = w_locs.nth(idx)
                            if await w_target.is_visible():
                                logging.info(f"[CASHIER-HUB-2] Clicking Wallet tab in bottom navbar ({w_sel})...")
                                await w_target.click(force=True)
                                await page.wait_for_timeout(2000)
                                clicked_bottom_nav = True
                                break
                    if clicked_bottom_nav:
                        break

                # 2. Second priority in Bottom Nav: Account / Mine / Profile Tab
                if not clicked_bottom_nav:
                    account_nav_selectors = [
                        "a:has-text('Account')", "button:has-text('Account')", "[role='button']:has-text('Account')",
                        ".van-tabbar-item:has-text('Account')", "[class*='tabbar']:has-text('Account')",
                        "a:has-text('Mine')", "button:has-text('Mine')", "[role='button']:has-text('Mine')",
                        ".van-tabbar-item:has-text('Mine')", "[class*='tabbar']:has-text('Mine')",
                        "a:has-text('Profile')", "button:has-text('Profile')", "[role='button']:has-text('Profile')",
                        "a:has-text('My')", "button:has-text('My')", ".van-tabbar-item:has-text('My')",
                        "a:has-text('Center')", "a:has-text('User')",
                        
                        # Hindi
                        "a:has-text('खाता')", "button:has-text('खाता')", "a:has-text('मेरा')", "a:has-text('प्रोफाइल')",
                        
                        # Chinese
                        "a:has-text('我的')", "button:has-text('我的')", ".van-tabbar-item:has-text('我的')",
                        "a:has-text('个人中心')", "button:has-text('个人中心')",
                        
                        # Vietnamese / Russian / Portuguese / Spanish
                        "a:has-text('Tài khoản')", "a:has-text('Của tôi')",
                        "a:has-text('Кабинет')", "a:has-text('Профиль')",
                        "a:has-text('Conta')", "a:has-text('Perfil')", "a:has-text('Mi cuenta')"
                    ]

                    for a_sel in account_nav_selectors:
                        a_locs = page.locator(a_sel)
                        if await a_locs.count() > 0:
                            for idx in range(await a_locs.count()):
                                a_target = a_locs.nth(idx)
                                if await a_target.is_visible():
                                    logging.info(f"[CASHIER-HUB-2] Clicking Account/Mine tab in bottom navbar ({a_sel})...")
                                    await a_target.click(force=True)
                                    await page.wait_for_timeout(2000)
                                    clicked_bottom_nav = True
                                    break
                        if clicked_bottom_nav:
                            break

                # 3. If we clicked Wallet or Account, sweep the newly rendered view for the Deposit action button!
                if clicked_bottom_nav:
                    await close_popups(page)
                    inner_deposit_selectors = [
                        "button:has-text('Deposit')", "a:has-text('Deposit')", "[role='button']:has-text('Deposit')",
                        "button:has-text('Recharge')", "a:has-text('Recharge')", "[role='button']:has-text('Recharge')",
                        "button:has-text('Add Money')", "a:has-text('Add Money')",
                        "button:has-text('जमा')", "a:has-text('जमा')", "button:has-text('रिचार्ज')", "a:has-text('रिचार्ज')",
                        "button:has-text('充值')", "a:has-text('充值')", ".van-button:has-text('充值')",
                        "button:has-text('Nạp tiền')", "a:has-text('Nạp tiền')",
                        "button:has-text('Пополнить')", "a:has-text('Пополнить')",
                        "button:has-text('Depositar')", "a:has-text('Depositar')",
                        "[class*='deposit']", "[class*='recharge']", ".van-button--primary"
                    ]

                    for in_sel in inner_deposit_selectors:
                        in_locs = page.locator(in_sel)
                        for in_i in range(await in_locs.count()):
                            in_target = in_locs.nth(in_i)
                            if await in_target.is_visible():
                                in_txt = ((await in_target.inner_text()) or "").strip()
                                if not is_safe_action_text(in_txt):
                                    continue
                                logging.info(f"[CASHIER-HUB-2] ✔ Clicked Deposit inside Account/Wallet view ({in_sel}: '{in_txt}')!")
                                txn_tracker["phase"] = "Gateway Discovery"
                                txn_tracker["action"] = f"Triggered Deposit inside Account/Wallet view ('{in_txt}')"
                                await in_target.scroll_into_view_if_needed()
                                await in_target.click(force=True)
                                await page.wait_for_timeout(2000)
                                cashier_reached = True
                                break
                        if cashier_reached:
                            break

                    if not cashier_reached:
                        logging.info("[CASHIER-HUB-2] Bottom/Sidebar nav clicked but no inner deposit button found. Recovering to home view...")
                        try:
                            await page.go_back()
                            await page.wait_for_timeout(1500)
                        except Exception:
                            pass

            except Exception as h2_err:
                logging.debug(f"[CASHIER-HUB-2] Bottom navbar sweep error: {h2_err}")

        # =========================================================================
        # HUB 3: Side Drawer / Top Hamburger Menu Sweep (Sportsbook & Exchange Apps)
        # =========================================================================
        if not cashier_reached:
            logging.info("[CASHIER-HUB-3] Checking Side Drawer / Hamburger Menu...")
            try:
                hamburger_selectors = [
                    "button.navbar-toggler", "button[aria-label*='menu' i]", "button[aria-label*='navigation' i]",
                    ".hamburger", ".menu-icon", ".nav-toggle", "[class*='drawer-toggle']",
                    "i.fa-bars", "svg[data-icon='bars']", "[class*='header'] button:has(svg)",
                    "header button:has-text('☰')", "span:has-text('☰')"
                ]
                for ham_sel in hamburger_selectors:
                    ham_loc = page.locator(ham_sel).first
                    if await ham_loc.count() > 0 and await ham_loc.is_visible():
                        logging.info(f"[CASHIER-HUB-3] Opening side menu via '{ham_sel}'...")
                        await ham_loc.click(force=True)
                        await page.wait_for_timeout(1200)

                        drawer_deposit = page.locator(
                            "button:has-text('Deposit'), a:has-text('Deposit'), [role='button']:has-text('Deposit'), "
                            "button:has-text('Cashier'), a:has-text('Cashier'), button:has-text('Banking'), a:has-text('Banking'), "
                            "button:has-text('Recharge'), a:has-text('Recharge'), button:has-text('जमा'), a:has-text('जमा'), "
                            "button:has-text('充值'), a:has-text('充值')"
                        ).first
                        if await drawer_deposit.count() > 0 and await drawer_deposit.is_visible():
                            logging.info("[CASHIER-HUB-3] ✔ Found Deposit in side drawer! Clicking...")
                            await drawer_deposit.click(force=True)
                            await page.wait_for_timeout(2000)
                            cashier_reached = True
                            break
                    if cashier_reached:
                        break
            except Exception as h3_err:
                logging.debug(f"[CASHIER-HUB-3] Side drawer sweep error: {h3_err}")

        # =========================================================================
        # HUB 4: Direct SPA Hash Route Fallback
        # =========================================================================
        if not cashier_reached:
            logging.info("[CASHIER-HUB-4] Attempting direct SPA cashier routes...")
            cur_url = page.url
            direct_routes = [
                "#/wallet/recharge", "#/recharge", "#/deposit", "#/wallet/deposit",
                "#/mine/recharge", "#/main/deposit", "/member/finance/deposit",
                "/deposit", "/recharge", "/wallet/recharge"
            ]
            for r_suffix in direct_routes:
                try:
                    target_route = cur_url.split("#")[0].rstrip("/") + "/" + r_suffix.lstrip("/")
                    logging.info(f"[CASHIER-HUB-4] Probing route: {target_route}")
                    await page.goto(target_route, wait_until="domcontentloaded", timeout=6000)
                    await page.wait_for_timeout(2500)
                    page_html = (await page.content()).lower()
                    if any(kw in page_html for kw in ["amount", "recharge", "deposit", "upi", "qr", "channel", "पेमेंट", "充值"]):
                        logging.info(f"[CASHIER-HUB-4] ✔ Successfully landed on cashier page at {target_route}")
                        cashier_reached = True
                        break
                except Exception:
                    pass

            if not cashier_reached and page.url != cur_url:
                try:
                    logging.info(f"[CASHIER-HUB-4] Probes did not match cashier. Reverting from '{page.url}' back to lobby '{cur_url}'...")
                    await page.goto(cur_url, wait_until="domcontentloaded", timeout=8000)
                    await page.wait_for_timeout(1500)
                except Exception as rev_err:
                    logging.debug(f"[CASHIER-HUB-4] Revert notice: {rev_err}")

        # =========================================================================
        # HUB 5: OmniParser Visual AI Fallback (Canvas / Icon-Only / Obfuscated SPAs)
        # =========================================================================
        if not cashier_reached:
            logging.info("[CASHIER-HUB-5] DOM hubs exhausted. Attempting OmniParser visual fallback for Deposit/Wallet...")
            omni_dep = await omniparser_click_by_intent(page, "deposit", forensic_store=forensic_store)
            if omni_dep:
                await page.wait_for_timeout(1500)
                try:
                    page_html = (await page.content()).lower()
                    if any(kw in page_html for kw in ["amount", "recharge", "deposit", "upi", "qr", "channel", "पेमेंट", "充值"]) or len(payment_apis) > 0:
                        logging.info(f"[CASHIER-HUB-5] ✔ Reached cashier via OmniParser visual fallback ({omni_dep.get('content')!r})")
                        txn_tracker["phase"] = "Gateway Discovery"
                        txn_tracker["action"] = f"Reached Cashier via OmniParser fallback ('{omni_dep.get('content', '')}')"
                        cashier_reached = True
                except Exception as omni_err:
                    logging.debug(f"[CASHIER-HUB-5] Post-click verification notice: {omni_err}")

        await page.wait_for_timeout(2000)

        # =========================================================================
        # 0A. EXCHANGE WHATSAPP / TELEGRAM DEPOSIT MODAL & TRIGGER HARVESTING
        # Specifically handles Indian Cricket Exchanges (BigBull365, SkyExchange, Powerplay, etc.)
        # =========================================================================
        wa_modal_found = False
        wa_modal_selectors = [
            "#whatsup-depositModal", ".whatsup-modal-wrapper", "[id*='whatsup' i]",
            "[class*='whatsup' i]", ".modal:has-text('Customer Support')",
            ".modal:has-text('WhatsApp')", ".modal:has-text('Deposit')",
            "[role='dialog']:has-text('WhatsApp')"
        ]
        for wa_sel in wa_modal_selectors:
            try:
                wa_loc = page.locator(wa_sel).first
                if await wa_loc.count() > 0:
                    modal_text = await page.evaluate(f"""() => {{
                        const el = document.querySelector('{wa_sel}');
                        if (!el) return '';
                        try {{
                            el.classList.add('show');
                            el.style.display = 'block';
                            el.style.opacity = '1';
                            el.style.zIndex = '99999';
                        }} catch(e) {{}}
                        return el.textContent || el.innerText || '';
                    }}""")
                    phone_numbers = re.findall(r"(?:\+91[\-\s]?)?[6-9]\d{9}", modal_text)
                    if phone_numbers or "whatsapp" in modal_text.lower():
                        wa_modal_found = True
                        logging.info(f"[CASHIER] ✔ Detected Exchange WhatsApp Deposit modal ({wa_sel})!")
                        deposit_channels = forensic_store.setdefault("deposit_channels", [])
                        for num in phone_numbers:
                            clean_num = num.replace(" ", "").replace("-", "")
                            entry = f"WhatsApp Deposit: {clean_num}"
                            if entry not in deposit_channels:
                                deposit_channels.append(entry)
                                logging.info(f"[CASHIER] ✔ Captured WhatsApp Deposit rail: {entry}")
                        
                        wa_links = await wa_loc.locator("a[href*='wa.me'], a[href*='whatsapp.com'], a[href*='t.me']").all()
                        for link in wa_links:
                            href = await link.get_attribute("href")
                            if href and href not in deposit_channels:
                                deposit_channels.append(f"Deposit Channel Link: {href}")
                                logging.info(f"[CASHIER] ✔ Captured Deposit Link: {href}")

                        txn_tracker["phase"] = "Cashier Resolution"
                        txn_tracker["action"] = f"Captured WhatsApp Deposit Modal ({wa_sel})"
                        break
            except Exception as wa_err:
                logging.debug(f"WhatsApp modal check notice: {wa_err}")

        # Scan for on-screen visible WhatsApp deposit icons/links (e.g. header support icon)
        try:
            on_page_wa = page.locator("a[href*='wa.me'], a[href*='whatsapp.com'], a[href*='api.whatsapp.com'], [class*='whatsapp' i] a, a:has([class*='whatsapp' i])")
            op_count = await on_page_wa.count()
            for op_i in range(min(op_count, 5)):
                op_el = on_page_wa.nth(op_i)
                if await op_el.is_visible():
                    op_href = (await op_el.get_attribute("href") or "").strip()
                    if op_href and any(dom in op_href.lower() for dom in ["wa.me", "whatsapp.com"]):
                        deposit_channels = forensic_store.setdefault("deposit_channels", [])
                        if op_href not in deposit_channels:
                            deposit_channels.append(f"WhatsApp Deposit Link: {op_href}")
                            logging.info(f"[CASHIER] ✔ Captured On-Screen WhatsApp Deposit Link: {op_href}")
                        wa_nums = re.findall(r"(?:wa\.me/(?:\+?91)?)(\d{10})", op_href)
                        for wn in wa_nums:
                            wn_entry = f"WhatsApp Deposit: {wn}"
                            if wn_entry not in deposit_channels:
                                deposit_channels.append(wn_entry)
                                logging.info(f"[CASHIER] ✔ Captured WhatsApp Phone: {wn}")
        except Exception as op_wa_err:
            logging.debug(f"On-screen WhatsApp check notice: {op_wa_err}")

        if wa_modal_found:
            logging.info("[CASHIER] ✔ WhatsApp deposit rails captured. Waiting 2s for video evidence recording...")
            await page.wait_for_timeout(2000)
            try:
                close_btn = page.locator("#whatsup-depositModal button, .whatsup-modal-wrapper button, [data-bs-dismiss='modal'], [data-dismiss='modal'], .modal .close, .modal .btn-close").first
                if await close_btn.count() > 0 and await close_btn.is_visible():
                    await close_btn.click()
                    await page.wait_for_timeout(1000)
            except Exception:
                pass

        await close_popups(page)
        await solve_cloudflare_turnstile(page)

        # =========================================================================
        # 0. WAIT FOR CASHIER DATA TO POPULATE & CLEAR LOADING TOASTS
        # =========================================================================
        logging.info("Waiting for cashier API responses and loading indicators to clear...")
        for wait_i in range(12):
            is_loading = await page.evaluate("""() => {
                const toast = document.querySelector('.van-toast, [class*="loading"], .van-loading, .loading-mask');
                if (!toast) return false;
                return toast.offsetWidth > 0 && toast.offsetHeight > 0;
            }""")
            has_channels = await page.evaluate("""() => {
                return !!document.querySelector('.van-cell, [class*="channel"], [class*="pay"], [class*="method"], input[name="channel"]');
            }""")
            if not is_loading and has_channels and wait_i >= 2:
                logging.info(f"✔ Cashier UI ready after {(wait_i+1)*600}ms.")
                break
            await page.wait_for_timeout(600)

        # =========================================================================
        # DEPOSIT CHANNEL DETECTION & SCRAPING
        # =========================================================================
        deposit_channel_patterns = re.compile(
            r"\b(upi|phonepe|paytm|gpay|google pay|bank transfer|net banking|neft|imps|rtgs|"
            r"crypto|bitcoin|usdt|eth|bnb|tron|wallet|qr|qr code|"
            r"whatsapp|whatsapp deposit|agent|cash|p2p|local transfer|"
            r"regular upi|fast upi|upi transfer|instant upi|manual upi|"
            r"card|credit card|debit card|visa|mastercard|"
            r"paytm wallet|airtel money|jio money|amazon pay|"
            r"arpay|innate upi|"
            r"यूपीआई|फोनपे|पेटीएम|बैंक|"
            r"快捷支付|网银|扫码|虚拟币)\b",
            re.IGNORECASE
        )

        try:
            all_channel_candidates = await page.evaluate("""() => {
                const results = new Set();
                const tabEls = document.querySelectorAll(
                    'a, button, [role="button"], [role="tab"], li, span.tab, .tab-item, ' +
                    '[class*="tab"], [class*="channel"], [class*="method"], [class*="payment"], ' +
                    '.van-radio, .van-cell, [class*="pay-type"]'
                );
                for (const el of tabEls) {
                    if (el.closest('.ui-overlay, .isShowFrostedGlassEffect, .modal-backdrop, .modal, [class*="agent" i], [class*="notice" i]')) continue;
                    const text = (el.innerText || el.textContent || '').trim();
                    if (text && text.length < 40 && text.length > 2) {
                        const low = text.toLowerCase();
                        if (low.includes('exclusive agent') || low.includes('invite') || low.includes('commission') || low.includes('benefits') || low.includes('download')) continue;
                        results.add(text);
                    }
                }
                document.querySelectorAll('img[alt]').forEach(img => {
                    if (img.closest('.ui-overlay, .isShowFrostedGlassEffect, .modal-backdrop, .modal')) return;
                    const alt = (img.getAttribute('alt') || '').trim();
                    if (alt && alt.length < 30) results.add(alt);
                });
                return Array.from(results);
            }""")

            matched_channels = []
            for candidate in all_channel_candidates:
                if deposit_channel_patterns.search(candidate):
                    clean = candidate.strip()
                    if clean not in matched_channels:
                        matched_channels.append(clean)

            if matched_channels and forensic_store is not None:
                existing = forensic_store.get("deposit_channels", [])
                for ch in matched_channels:
                    if ch not in existing:
                        existing.append(ch)
                forensic_store["deposit_channels"] = existing
                logging.info(f"GAP-3: Captured {len(matched_channels)} deposit channel(s): {matched_channels}")

        except Exception as e:
            logging.debug(f"Deposit channel scrape error: {e}")

        # =========================================================================
        # 1. PAYMENT METHOD TABS (e.g. UPI-QR, Innate UPI-QR, PAYTM-QR, USDT)
        # =========================================================================
        try:
            top_payment_tabs = page.locator(
                "[class*='pay-method'] [class*='item'], [class*='payment-item'], "
                ".van-grid-item, [class*='recharge-type'] [class*='item'], "
                "[role='tab']"
            ).filter(
                has_text=re.compile(r"\b(upi|phonepe|paytm|innate|arpay|qr|usdt)\b", re.IGNORECASE)
            )
            tab_cnt = await top_payment_tabs.count()
            if tab_cnt > 0:
                logging.info(f"Found {tab_cnt} top payment method tabs. Clicking primary tab...")
                for ti in range(min(tab_cnt, 3)):
                    t_el = top_payment_tabs.nth(ti)
                    if await t_el.is_visible():
                        t_txt = ((await t_el.inner_text()) or "").strip().replace("\n", " ")[:40]
                        logging.info(f"Selecting top payment method tab: '{t_txt}'")
                        txn_tracker["phase"] = "Channel Selection"
                        txn_tracker["action"] = f"Selected payment method tab ('{t_txt}')"
                        try:
                            await t_el.click(force=True)
                            await page.wait_for_timeout(1000)
                            break
                        except Exception:
                            pass
        except Exception as tab_e:
            logging.debug(f"Top payment tab click note: {tab_e}")

        # =========================================================================
        # 2. PAYMENT CHANNEL SELECTION & EXPANDABLE CHANNEL PICKER RESOLUTION
        # =========================================================================
        channel_selected = False
        try:
            # Check if channel is already selected or collapsed
            for ch_attempt in range(3):
                # A. Check for Collapsed Channel Picker Cards (e.g. RajaLucky 'Select channel' cell)
                collapsed_channel_triggers = [
                    ".van-cell:has-text('Select channel')", "div:has-text('Select channel')",
                    "[class*='cell']:has-text('Select channel')", "[class*='channel']:has-text('Select channel')",
                    "div:has-text('Choose channel')", "div:has-text('Payment Method')",
                    "div:has-text('चैनल चुनें')", "div:has-text('भुगतान विधि')",
                    ".van-cell:has-text('选择通道')", "div:has-text('选择通道')", "div:has-text('支付方式')",
                    "[class*='select-channel']", "[class*='channel-select']", "[class*='pay-method-select']"
                ]

                # First check if a channel card is already open on screen
                active_channel_card = page.locator(
                    "[class*='payList'] [class*='item'], [class*='pay-list'] [class*='item'], "
                    "[class*='channel'] [class*='item'], [class*='channels'] [class*='item'], "
                    "[class*='channel-item'], .van-grid-item, .van-radio, [role='radio'], "
                    "button, [role='button']"
                ).filter(
                    has_text=re.compile(r"^\s*(phonepe_qr|paytm_qr|upi_qr|channel\s*[0-9a-z]+|innate|arpay)\s*$", re.IGNORECASE)
                ).first
                if await active_channel_card.count() > 0 and await active_channel_card.is_visible():
                    c_txt = ((await active_channel_card.inner_text()) or "").strip()[:50]
                    if len(c_txt) <= 40:
                        logging.info(f"✔ Visible active channel card already present: '{c_txt}'. Clicking to ensure selection...")
                        txn_tracker["phase"] = "Channel Selection"
                        txn_tracker["action"] = f"Selected active channel card ('{c_txt}')"
                        try:
                            await active_channel_card.click(force=True)
                            channel_selected = True
                            await page.wait_for_timeout(800)
                            break
                        except Exception:
                            pass

                # If not selected, click trigger to open drawer
                for trigger_sel in collapsed_channel_triggers:
                    trig_loc = page.locator(trigger_sel).first
                    if await trig_loc.count() > 0 and await trig_loc.is_visible():
                        trig_text = ((await trig_loc.inner_text()) or "").strip()[:50]
                        logging.info(f"✔ Clicking channel row ('{trig_text}') to expand options (attempt {ch_attempt+1})...")
                        try:
                            await trig_loc.scroll_into_view_if_needed()
                            await trig_loc.click(force=True)
                            await page.wait_for_timeout(1200)

                            # Look for channel items in popup drawer
                            popup_channel_options = page.locator(
                                ".van-action-sheet__item, .van-popup [class*='cell'], .van-popup [class*='item'], "
                                ".van-dialog [class*='item'], .van-action-sheet [class*='item'], "
                                "[role='dialog'] [class*='channel'], [role='dialog'] li, "
                                ".van-popup div:has-text('UPI'), .van-popup div:has-text('Paytm'), "
                                ".van-popup div:has-text('PhonePe'), .van-popup div:has-text('QR')"
                            )
                            p_count = await popup_channel_options.count()
                            if p_count > 0:
                                logging.info(f"Found {p_count} channel options in popup sheet. Selecting first option...")
                                for pi in range(p_count):
                                    p_opt = popup_channel_options.nth(pi)
                                    if await p_opt.is_visible():
                                        p_txt = ((await p_opt.inner_text()) or "").strip()[:60]
                                        logging.info(f"Clicking popup channel option: '{p_txt}'")
                                        await p_opt.click(force=True)
                                        await page.wait_for_timeout(1000)
                                        channel_selected = True
                                        if p_txt and forensic_store is not None:
                                            existing_ch = forensic_store.setdefault("deposit_channels", [])
                                            if p_txt not in existing_ch:
                                                existing_ch.append(p_txt)
                                        break
                        except Exception as pop_err:
                            logging.debug(f"Popup channel selection error: {pop_err}")
                    if channel_selected:
                        break

                if channel_selected:
                    break
                await page.wait_for_timeout(800)

            # B. Check On-Screen Channel Radios / Labels fallback
            if not channel_selected:
                channel_labels = page.locator(
                    "label:has-text('Channel'), "
                    "label:has(input[name='channel']), "
                    "label:has(input[type='radio']), "
                    "[class*='channel'] label, "
                    ".checkmark, .van-radio, [class*='pay-item']"
                )
                lbl_count = await channel_labels.count()
                if lbl_count > 0:
                    logging.info(f"Found {lbl_count} channel label candidates. Force-clicking first available...")
                    for li in range(lbl_count):
                        lbl = channel_labels.nth(li)
                        if await lbl.is_visible():
                            lbl_text = ((await lbl.inner_text()) or "").strip()[:60]
                            logging.info(f"Clicking channel label: '{lbl_text}'")
                            try:
                                await lbl.scroll_into_view_if_needed()
                                await lbl.click(force=True)
                                await page.wait_for_timeout(800)
                                channel_selected = True
                                if lbl_text and forensic_store is not None:
                                    existing_ch = forensic_store.setdefault("deposit_channels", [])
                                    if lbl_text not in existing_ch:
                                        existing_ch.append(lbl_text)
                                break
                            except Exception as l_err:
                                logging.debug(f"Channel label click failed: {l_err}")

            if channel_selected:
                logging.info("✔ Deposit channel selected successfully. Amount inputs unlocked!")
                await page.wait_for_timeout(800)
            else:
                logging.warning("No explicit deposit channel selector found — proceeding to amount entry.")

        except Exception as ch_err:
            logging.warning(f"Channel selection error: {ch_err}")

        # =========================================================================
        # 3. QUICK AMOUNT CHIP SELECTION (₹500 / ₹1000 / ₹5000)
        # =========================================================================
        await resolve_order_cancellation_hurdle(page)
        txn_tracker["phase"] = "Order Submission"
        txn_tracker["action"] = "Selecting deposit amount (₹500)"

        try:
            confirm_dialog_btns = page.locator(
                ".van-dialog__confirm, button:has-text('I want to continue'), "
                "p:has-text('I want to continue'), button:has-text('Confirm'), "
                "button.sure, button:has-text('OK'), .van-dialog button"
            )
            if await confirm_dialog_btns.count() > 0 and await confirm_dialog_btns.first.is_visible():
                logging.info("✔ Confirming pre-amount dialog popup...")
                await confirm_dialog_btns.first.click(force=True)
                await page.wait_for_timeout(600)
        except Exception:
            pass

        amount_buttons = page.locator("button, a, [role='button'], span, div, .van-tag, .van-button").filter(
            has_text=re.compile(r"^\s*([+₹]?\s*(?:100|150|200|300|500|1[,.]?000|5[,.]?000)|(?:100|150|200|300|500|1000|5000))\s*$", re.IGNORECASE)
        )
        if await amount_buttons.count() > 0:
            for ab_i in range(min(await amount_buttons.count(), 3)):
                ab = amount_buttons.nth(ab_i)
                if await ab.is_visible():
                    ab_txt = ((await ab.inner_text()) or "").strip()
                    logging.info(f"✔ Found quick deposit amount chip ('{ab_txt}')! Clicking...")
                    txn_tracker["action"] = f"Selected quick deposit amount chip ('{ab_txt}')"
                    try:
                        await ab.click(force=True)
                        await page.wait_for_timeout(800)
                        break
                    except Exception:
                        pass

        # =========================================================================
        # 4. AMOUNT INPUT FIELD FILLING
        # =========================================================================
        try:
            is_login_modal_open = await page.evaluate("""() => {
                const passInputs = [...document.querySelectorAll('input[type="password"]')].filter(
                    inp => inp.offsetWidth > 0 && inp.offsetHeight > 0
                );
                if (passInputs.length > 0) return true;

                const authDialogs = [...document.querySelectorAll('.van-dialog, [role="dialog"], .modal, form[class*="login" i]')].filter(el => {
                    if (el.offsetWidth <= 0 || el.offsetHeight <= 0) return false;
                    const text = (el.innerText || '').toLowerCase();
                    return text.includes('enter password') || text.includes('login with demo id') || text.includes('sign in');
                });
                return authDialogs.length > 0;
            }""")

            if is_login_modal_open:
                logging.warning("⚠️ Login modal is currently open on screen. Skipping deposit amount injection until authenticated.")
            else:
                amount_inputs = page.locator(
                    "input[name='amount'], input[name*='amount' i], input[placeholder*='amount' i], "
                    "input[placeholder*='deposit' i], input[placeholder*='राशि' i], input[placeholder*='金额' i]"
                )
                cnt = await amount_inputs.count()
                amount_filled = False
                for idx in range(cnt):
                    inp = amount_inputs.nth(idx)
                    if await inp.is_visible():
                        inp_info = await page.evaluate("""(el) => {
                            const name = (el.name || '').toLowerCase();
                            const id = (el.id || '').toLowerCase();
                            const ph = (el.placeholder || '').toLowerCase();
                            const type = (el.type || '').toLowerCase();
                            const parent = (el.closest('form, div') ? el.closest('form, div').innerText : '').toLowerCase();
                            return { name, id, ph, type, parent };
                        }""", await inp.element_handle())
                        
                        is_auth_field = any(k in inp_info["name"] or k in inp_info["id"] or k in inp_info["ph"] for k in ["mobile", "phone", "user", "pass", "login", "account"])
                        if is_auth_field:
                            continue

                        logging.info("Found visible deposit amount input! Filling 500 in human-like cadence...")
                        await human_type(inp, "500", min_delay_ms=80, max_delay_ms=150)
                        await page.wait_for_timeout(500)
                        amount_filled = True
                        break

                if not amount_filled:
                    amt_injected = await page.evaluate("""() => {
                        const isAuthKey = (s) => ['mobile', 'phone', 'user', 'pass', 'login', 'account'].some(k => (s || '').toLowerCase().includes(k));
                        const inps = [...document.querySelectorAll('input')].filter(i => {
                            if (i.offsetWidth <= 0 || i.offsetHeight <= 0) return false;
                            const name = i.name || '';
                            const ph = i.placeholder || '';
                            const id = i.id || '';
                            if (isAuthKey(name) || isAuthKey(ph) || isAuthKey(id)) return false;
                            if (i.closest('form[class*="login" i], div[class*="login" i], div[class*="auth" i]')) return false;
                            return (name === 'amount' || name.toLowerCase().includes('amount') || ph.toLowerCase().includes('amount') || ph.toLowerCase().includes('deposit') || ph.includes('金额') || ph.includes('राशि'));
                        });
                        if (inps.length > 0) {
                            const inp = inps[0];
                            inp.focus();
                            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
                            if (nativeSetter) {
                                nativeSetter.call(inp, "500");
                            } else {
                                inp.value = "500";
                            }
                            inp.dispatchEvent(new Event('input', { bubbles: true }));
                            inp.dispatchEvent(new Event('change', { bubbles: true }));
                            return true;
                        }
                        return false;
                    }""")
                    if amt_injected:
                        logging.info("✔ Injected deposit amount '500' via JS native setter successfully!")
                        await page.wait_for_timeout(500)
        except Exception as amt_err:
            logging.debug(f"Amount input injection warning: {amt_err}")

        # Audit form issues before submitting
        await audit_form_before_submit(page, forensic_store)

        # =========================================================================
        # 5. SUBMIT / PAY NOW MULTILINGUAL TRIGGER (Scroll to Bottom First)
        # =========================================================================
        try:
            logging.info("Scrolling down to ensure bottom fixed submit bar is in view...")
            await page.evaluate("window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' })")
            await page.wait_for_timeout(600)
        except Exception:
            pass

        next_selectors = [
            # Exact amount buttons & styled fixed action bars (e.g. Lottery7/RajaLucky 'Deposit ₹500.00')
            ".Recharge__container-rechageBtn",
            "[class*='rechageBtn' i]",
            "[class*='rechargeBtn' i]",
            ".Recharge__content-fixed-box > div:last-child",
            "[class*='content-fixed-box'] > div:last-child",
            "[class*='fixed-box'] div:has-text('Deposit')",
            "[class*='content-fixed'] div:has-text('Deposit')",
            "div:has-text('Deposit ₹500')",
            "div:has-text('Deposit ₹')",
            ".van-button:has-text('Deposit ₹')", "button:has-text('Deposit ₹')", "div.van-button:has-text('Deposit ₹')",
            ".van-button:has-text('Deposit 500')", "button:has-text('Deposit 500')", "div.van-button:has-text('Deposit 500')",
            ".van-button:has-text('Recharge ₹')", "button:has-text('Recharge ₹')", "div.van-button:has-text('Recharge ₹')",
            
            # English standard buttons
            ".submit_stake_btn12", "button:has-text('SUBMIT')", "button:has-text('Submit')",
            "button:has-text('Confirm')", "button:has-text('Recharge')", "button:has-text('Pay Now')",
            "button:has-text('Pay')", "button:has-text('Proceed')", "button:has-text('Next')",
            "a:has-text('Next')", "div:has-text('Next')", "[role='button']:has-text('Next')",
            "button:has-text('Deposit')", "button[type='submit']", "input[type='submit']",
            "a:has-text('Confirm')", "a:has-text('Submit')", "a:has-text('Recharge')",
            "a:has-text('Pay')", "[role='button']:has-text('SUBMIT')",
            "[role='button']:has-text('Submit')", "[role='button']:has-text('Confirm')",
            "[role='button']:has-text('Recharge')", ".van-button:has-text('Confirm')",
            ".van-button:has-text('Recharge')", ".van-button:has-text('Deposit')",
            
            # Hindi
            "button:has-text('पुष्टि करें')", "button:has-text('जमा करें')",
            "button:has-text('पे करें')", "button:has-text('आगे बढ़ें')", "button:has-text('भुगतान करें')",
            
            # Chinese
            ".van-button:has-text('立即充值')", "button:has-text('立即充值')", "button:has-text('充值')",
            "button:has-text('确定')", "button:has-text('确认')", "button:has-text('提交')",
            "button:has-text('立即支付')",
            
            # Vietnamese / Russian / Portuguese / Spanish
            "button:has-text('Nạp ngay')", "button:has-text('Xác nhận')", "button:has-text('Thanh toán')",
            "button:has-text('Пополнить')", "button:has-text('Подтвердить')", "button:has-text('Оплатить')",
            "button:has-text('Confirmar')", "button:has-text('Pagar')", "button:has-text('Continuar')"
        ]

        current_payment_tab_index = 0
        for submit_attempt in range(4):
            logging.info(f"Submit attempt {submit_attempt + 1}/4...")

            submit_clicked = False
            for n_sel in next_selectors:
                n_loc = page.locator(n_sel)
                count = await n_loc.count()
                # Iterate from bottom-most matching element to avoid clicking header titles
                for idx in reversed(range(count)):
                    btn = n_loc.nth(idx)
                    if not await btn.is_visible():
                        continue
                    btn_text = ((await btn.inner_text()) or "").strip().lower()
                    is_disabled = await btn.get_attribute("disabled")
                    if is_disabled is not None:
                        continue
                    if any(skip in btn_text for skip in ["history", "record", "turnover", "statement", "रिकॉर्ड", "记录", "lịch sử"]):
                        continue

                    # Filter out buttons inside promotional / announcement popups (e.g. Next > on ad banners)
                    is_inside_promo = await btn.evaluate("""(el) => {
                        const overlay = el.closest('.ui-overlay, .isShowFrostedGlassEffect, .modal, .van-dialog, [role="dialog"], [class*="agent" i], [class*="notice" i], [class*="promo" i]');
                        if (!overlay) return false;
                        const txt = (overlay.innerText || '').toLowerCase();
                        return txt.includes('exclusive agent') || txt.includes('download app') || txt.includes('benefit') || txt.includes('bonus') || txt.includes('envelope');
                    }""")
                    if is_inside_promo:
                        logging.debug(f"Skipping button '{btn_text}' located inside promotional overlay.")
                        continue
                    logging.info(f"Clicking bottom submit button ({n_sel}: '{btn_text}')...")
                    txn_tracker["phase"] = "Order Submission"
                    txn_tracker["action"] = f"Clicked bottom submit button ({n_sel}: '{btn_text}')"
                    try:
                        await btn.scroll_into_view_if_needed()
                        await page.wait_for_timeout(300)
                        await btn.click(force=True)
                        try:
                            await page.evaluate("""(el) => {
                                if (el) {
                                    el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
                                    el.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
                                    el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
                                    el.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
                                    el.dispatchEvent(new MouseEvent('click', { bubbles: true }));
                                    try {
                                        el.dispatchEvent(new TouchEvent('touchstart', { bubbles: true }));
                                        el.dispatchEvent(new TouchEvent('touchend', { bubbles: true }));
                                    } catch(e) {}
                                }
                            }""", await btn.element_handle())
                        except Exception:
                            pass
                        submit_clicked = True
                        break
                    except Exception as click_err:
                        logging.debug(f"Submit click error: {click_err}")
                if submit_clicked:
                    break

            if not submit_clicked:
                try:
                    js_clicked = await page.evaluate(r"""
                        () => {
                            const candidates = [...document.querySelectorAll('button:not([disabled]), [role=button]:not([disabled]), .van-button:not([disabled]), div[class*="btn" i]:not([disabled]), div[class*="rechage" i]:not([disabled]), div[class*="recharge" i]:not([disabled]), [class*="fixed-box"] > div:last-child')]
                                .filter(b => /(deposit\s*₹|deposit\s*500|deposit|recharge\s*₹|recharge|pay\s*now|pay|confirm|submit|proceed|पुष्टि|पे|充值|确定|xác nhận|nạp|оплатить|pagar)/i.test(b.innerText || ''))
                                .filter(b => !/(history|record|turnover|statement|रिकॉर्ड|记录)/i.test(b.innerText || ''));
                            if (candidates.length > 0) {
                                const targetBtn = candidates[candidates.length - 1]; // Pick bottom submit button
                                targetBtn.scrollIntoView();
                                targetBtn.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
                                targetBtn.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }));
                                targetBtn.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
                                targetBtn.dispatchEvent(new MouseEvent('mouseup', { bubbles: true }));
                                targetBtn.click();
                                return true;
                            }
                            return false;
                        }
                    """)
                    if js_clicked:
                        submit_clicked = True
                        logging.info("JS fallback bottom submit dispatched.")
                        txn_tracker["phase"] = "Order Submission"
                        txn_tracker["action"] = "Dispatched JS bottom submit button click"
                except Exception:
                    pass

            if not submit_clicked:
                logging.warning("No submit button found on this attempt.")
                break

            dom_result = await wait_with_stuck_detection(
                page,
                timeout_ms=8000,
                action_name=f"submit_attempt_{submit_attempt + 1}",
                forensic_store=forensic_store
            )

            if dom_result == "changed":
                logging.info(f"✔ Submit attempt {submit_attempt + 1} succeeded (DOM/URL/Tab changed).")
                break

            # Channel offline failover detection
            is_channel_down = await page.evaluate(r"""() => {
                const text = (document.body ? document.body.innerText : '').toLowerCase();
                return /unable to collect|channel.*temporarily|channel.*unable|channel.*disabled|channel.*maintenance|try again later/i.test(text);
            }""")

            if is_channel_down:
                logging.warning(f"[CASHIER] ⚠️ Channel offline modal detected on submit attempt {submit_attempt + 1}. Initiating failover...")
                new_tab = await handle_channel_failure_and_switch(page, forensic_store, current_tab_index=current_payment_tab_index)
                if new_tab >= 0:
                    current_payment_tab_index = new_tab
                    logging.info(f"[CASHIER] Switched to tab {current_payment_tab_index}. Retrying deposit submit...")
                    await page.wait_for_timeout(800)
                    continue

            if dom_result == "recovered":
                logging.info(f"Recovered from stuck state. Retrying submit (attempt {submit_attempt + 2})...")
                await page.wait_for_timeout(500)
                await audit_form_before_submit(page, forensic_store)
                continue

            else:
                err = await read_and_fix_validation_errors(page, forensic_store)
                if err:
                    logging.info(f"Error feedback applied: '{err[:100]}'. Retrying...")
                    await page.wait_for_timeout(600)
                    continue
                logging.warning("Submit stuck with no recoverable error. Moving to QR scan across all tabs.")
                break

        # =========================================================================
        # QR CODE & BANK MULE EVIDENCE CAPTURE (20 SECONDS MULTI-TAB POLL)
        # =========================================================================
        logging.info("Scanning for dynamic QR code / UPI VPA / bank details post-submit...")
        txn_tracker["phase"] = "Cashier Resolution"
        txn_tracker["action"] = "Polling dynamic QR & Cashier checkout"
        qr_found = False
        bank_found = False

        for poll_iter in range(20):
            await page.wait_for_timeout(1000)

            # -------------------------------------------------------------------------
            # PRIMARY PATH FIRST: Scan for dynamic QR code / UPI VPA / bank details
            # Ensures 100% zero-regression for all platforms that load gateways directly
            # -------------------------------------------------------------------------
            try:
                all_pages = page.context.pages if hasattr(page, 'context') and page.context else [page]
                for p in all_pages:
                    if p.is_closed():
                        continue

                    all_frames = p.frames
                    for fr in all_frames:
                        try:
                            fr_html = (await fr.content()).lower()

                            qr_signals = [
                                "canvas", "[class*='qr']", "[id*='qr']", "img[alt*='qr' i]",
                                "[class*='barcode']", "[class*='upi-qr']", "[class*='qrcode']",
                                "img[src*='qr' i]", "svg[class*='qr' i]", "svg[id*='qr' i]", "div[data-qr]"
                            ]
                            if not qr_found:
                                for qr_sel in qr_signals:
                                    qr_el = fr.locator(qr_sel).first
                                    if await qr_el.count() > 0 and await qr_el.is_visible():
                                        qr_found = True
                                        logging.info(f"✔ QR code detected ({qr_sel}) in frame/tab '{p.url}' after {poll_iter+1}s")
                                        if forensic_store is not None:
                                            forensic_store["qr_detected_post_submit"] = True
                                        try:
                                            await p.bring_to_front()
                                        except Exception:
                                            pass
                                        break

                            bank_kws = ["ifsc", "account no", "account number", "bank name",
                                        "vpa", "upi id", "@upi", "@okicici", "@ybl", "@paytm",
                                        "@okhdfcbank", "@axl", "@sbi", "@kotak",
                                        "account holder", "beneficiary", "payee"]
                            if not bank_found and any(kw in fr_html for kw in bank_kws):
                                bank_found = True
                                logging.info(f"✔ Bank/UPI mule details detected in frame/tab '{p.url}' after {poll_iter+1}s")
                                if forensic_store is not None:
                                    forensic_store["bank_details_detected"] = True
                                    vpa_matches = re.findall(r'([a-zA-Z0-9.\-_]+@[a-zA-Z0-9]+)', fr_html)
                                    for v in vpa_matches:
                                        if not any(x in v.lower() for x in ["example.com", "@vite", "@webpack", "@types", "@media"]):
                                            vpas = forensic_store.setdefault("captured_vpas", [])
                                            if v not in vpas:
                                                vpas.append(v)
                                try:
                                    await p.bring_to_front()
                                except Exception:
                                    pass

                        except Exception:
                            pass

                # If primary detection succeeds, break immediately to record forensic proof
                if qr_found or bank_found:
                    logging.info("✔ Financial evidence captured. Allowing 4s for high-res video recording...")
                    await page.wait_for_timeout(4000)
                    break

            except Exception as poll_err:
                logging.debug(f"Post-submit poll error: {poll_err}")

            # -------------------------------------------------------------------------
            # LEVEL 4 FALLBACK: Only triggers if NO QR or bank details found after 3s
            # Allows standard direct gateways to render undisturbed without interference
            # -------------------------------------------------------------------------
            if not qr_found and not bank_found and poll_iter >= 3:
                try:
                    action_taken = await resolve_deposit_voucher_and_wallet_picker(page, forensic_store, txn_tracker)
                    if action_taken:
                        logging.info("[CASHIER-FALLBACK] Deposit voucher / KYC wallet action executed. Waiting 3s for gateway telemetry...")
                        await page.wait_for_timeout(3000)
                    elif poll_iter >= 8:
                        # Secondary Fallback: Clear stale uncompleted order hurdle if blocking
                        c_cleared = await resolve_order_cancellation_hurdle(page)
                        if c_cleared:
                            logging.info("[CASHIER-FALLBACK] Cleared order cancellation hurdle during poll. Waiting 2s...")
                            await page.wait_for_timeout(2000)
                except Exception as p_act_err:
                    logging.debug(f"[CASHIER-FALLBACK] Notice during fallback interaction: {p_act_err}")

        if not qr_found and not bank_found:
            logging.warning("No dynamic QR/bank details detected. Performing smooth scroll for video forensic usefulness.")
            try:
                await page.evaluate("window.scrollBy({ top: 300, behavior: 'smooth' })")
                await page.wait_for_timeout(1500)
                await page.evaluate("window.scrollBy({ top: -300, behavior: 'smooth' })")
                await page.wait_for_timeout(1500)
            except Exception:
                pass

    except Exception as e:
        logging.warning(f"Phase 4 Financial Navigation: {e}")
