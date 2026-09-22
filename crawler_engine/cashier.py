import re
import asyncio
import logging
from playwright.async_api import Page
from crawler_engine.solvers import (
    solve_slider_puzzle,
    close_popups,
    dismiss_role_dialogs
)
from crawler_engine.auth import check_and_handle_in_crawl_login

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
                is_404 = await page.evaluate("() => document.body.innerText.includes('404') && (document.body.innerText.includes('Ooops') || document.body.innerText.includes('Not Found'))")
                if is_404:
                    logging.warning("Detected 404 error page after click. Recovering to home...")
                    back_btn = page.locator("button:has-text('BACK TO HOME'), a:has-text('BACK TO HOME'), text='BACK TO HOME'").first
                    if await back_btn.is_visible():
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
                '.el-message', '.swal2-popup', '.modal-body p'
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
            ".van-overlay, [class*='popup'] [class*='close'], button:has-text('×'), button:has-text('✕')"
        )
        if await overlay_closers.count() > 0 and await overlay_closers.first.is_visible():
            await overlay_closers.first.click(force=True)
            logging.info("[STUCK-DETECT] Recovery 4: Dismissed blocking overlay.")
            await page.wait_for_timeout(500)
            recovery_applied = True
    except Exception:
        pass

    if recovery_applied:
        logging.info("[STUCK-DETECT] Recovery steps applied. Returning 'recovered'.")
        return "recovered"

    logging.warning("[STUCK-DETECT] No recovery possible. Returning 'stuck'. Crawler will continue to next phase.")
    return "stuck"


async def phase_4_financial_execution(page: Page, state_callback=None, creds: dict = None, otp_callback=None, forensic_store: dict = None):
    """Critical Phase: Navigate to Deposit/Wallet and trigger QR Code."""
    logging.info("Phase 4: Financial Execution (Hunting QR Codes)...")
    if state_callback:
        state_callback("current_phase", "financial")

    await close_popups(page)
    if creds:
        await check_and_handle_in_crawl_login(page, creds, otp_callback)

    try:
        await dismiss_role_dialogs(page)

        primary_deposit_selectors = [
            "button:has-text('DEPOSIT')", "button:has-text('Deposit')",
            "a:has-text('DEPOSIT')", "a:has-text('Deposit')",
            "[role='button']:has-text('DEPOSIT')", "[role='button']:has-text('Deposit')",
            "a[href*='deposit' i]", "button[onclick*='deposit' i]",
            ".deposit-btn", ".btn-deposit", "button.deposit", "a.deposit",
            ".van-button:has-text('Deposit')", ".van-button:has-text('充值')",
            "button:has-text('Recharge')", "a:has-text('Recharge')",
            "[role='button']:has-text('Recharge')", "button:has-text('Add Money')",
            "a:has-text('Add Money')", "button:has-text('Cashier')",
            "a:has-text('Cashier')", "button:has-text('Wallet')", "a:has-text('Wallet')"
        ]

        clicked = False
        for d_sel in primary_deposit_selectors:
            locs = page.locator(d_sel)
            count = await locs.count()
            for i in range(count):
                loc = locs.nth(i)
                if await loc.is_visible():
                    text_peek = ((await loc.inner_text()) or "").strip()
                    if any(bad in text_peek.lower() for bad in ["turnover", "history", "statement", "record"]):
                        continue
                    logging.info(f"Found targeted Deposit element ({d_sel}: '{text_peek}')! Clicking...")
                    await loc.scroll_into_view_if_needed()
                    await page.wait_for_timeout(400)
                    await loc.click(force=True)
                    clicked = True
                    break
            if clicked:
                break

        if not clicked:
            leaf_locators = page.locator("button, a, [role='button'], span, p").filter(
                has_text=re.compile(r"^\s*(deposit|recharge|cashier|add money|充值)\s*$", re.IGNORECASE)
            )
            count = await leaf_locators.count()
            for i in range(count):
                loc = leaf_locators.nth(i)
                if await loc.is_visible():
                    logging.info("Found exact leaf Deposit element! Clicking...")
                    await loc.scroll_into_view_if_needed()
                    await loc.click(force=True)
                    clicked = True
                    break

        if not clicked:
            cur_url = page.url
            for r_suffix in ["/member/finance/deposit", "#/deposit", "#/recharge", "#/wallet/recharge", "/deposit"]:
                try:
                    target_route = cur_url.split("#")[0].rstrip("/") + "/" + r_suffix.lstrip("/")
                    logging.info(f"Attempting direct SPA cashier route: {target_route}")
                    await page.goto(target_route, wait_until="domcontentloaded", timeout=6000)
                    await page.wait_for_timeout(2500)
                    page_html = (await page.content()).lower()
                    if any(kw in page_html for kw in ["amount", "recharge", "deposit", "upi", "qr"]):
                        clicked = True
                        break
                except Exception:
                    pass

        if not clicked:
            logging.warning("Could not locate explicit deposit button, checking page for existing cashier inputs...")

        await page.wait_for_timeout(2000)
        await close_popups(page)

        deposit_channel_patterns = re.compile(
            r"\b(upi|phonepe|paytm|gpay|google pay|bank transfer|net banking|neft|imps|rtgs|"
            r"crypto|bitcoin|usdt|eth|bnb|tron|wallet|qr|qr code|"
            r"whatsapp|whatsapp deposit|agent|cash|p2p|local transfer|"
            r"regular upi|fast upi|upi transfer|instant upi|manual upi|"
            r"card|credit card|debit card|visa|mastercard|"
            r"paytm wallet|airtel money|jio money|amazon pay)\b",
            re.IGNORECASE
        )

        try:
            all_channel_candidates = await page.evaluate("""() => {
                const results = new Set();
                const tabEls = document.querySelectorAll(
                    'a, button, [role="button"], [role="tab"], li, span.tab, .tab-item, ' +
                    '[class*="tab"], [class*="channel"], [class*="method"], [class*="payment"]'
                );
                for (const el of tabEls) {
                    const text = (el.innerText || el.textContent || '').trim();
                    if (text && text.length < 40 && text.length > 2) {
                        results.add(text);
                    }
                }
                document.querySelectorAll('img[alt]').forEach(img => {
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

            if matched_channels:
                existing = forensic_store.get("deposit_channels", [])
                for ch in matched_channels:
                    if ch not in existing:
                        existing.append(ch)
                forensic_store["deposit_channels"] = existing
                logging.info(f"GAP-3: Captured {len(matched_channels)} deposit channel(s): {matched_channels}")

        except Exception as e:
            logging.debug(f"Deposit channel scrape error: {e}")

        payment_tabs = page.locator("a, button, [role='button'], [role='tab'], span, li, div").filter(
            has_text=re.compile(
                r"\b(upi|phonepe|paytm|gpay|google pay|bank|bank transfer|net banking|crypto|whatsapp|qr code|card)\b",
                re.IGNORECASE
            )
        )

        count = await payment_tabs.count()
        if count > 0:
            logging.info(f"Found {count} payment option candidates. Exploring tabs...")
            for i in range(min(count, 6)):
                tab = payment_tabs.nth(i)
                if await tab.is_visible():
                    tab_text = (await tab.inner_text()).strip()
                    if len(tab_text) < 35:
                        logging.info(f"Clicking payment tab: '{tab_text}'")
                        try:
                            await tab.click(force=True)
                            await page.wait_for_timeout(1800)
                            post_click_channels = await page.evaluate("""() => {
                                const results = new Set();
                                document.querySelectorAll('[class*="channel"], [class*="method"], [class*="tab"], [role="tab"]').forEach(el => {
                                    const text = (el.innerText || '').trim();
                                    if (text && text.length < 40) results.add(text);
                                });
                                return Array.from(results);
                            }""")
                            for ch in post_click_channels:
                                if deposit_channel_patterns.search(ch):
                                    existing = forensic_store.setdefault("deposit_channels", [])
                                    if ch not in existing:
                                        existing.append(ch)
                        except Exception:
                            pass

        amount_buttons = page.locator("button, a, [role='button'], span, div").filter(
            has_text=re.compile(r"^\s*(₹?\s*5[,.]?000|₹?\s*1[,.]?000|₹?\s*500)\s*$", re.IGNORECASE)
        )
        if await amount_buttons.count() > 0 and await amount_buttons.first.is_visible():
            logging.info("Found quick deposit amount button! Clicking...")
            try:
                await amount_buttons.first.click(force=True)
                await page.wait_for_timeout(1000)
            except Exception:
                pass

        try:
            is_login_modal_open = await page.evaluate("""() => {
                const modals = [...document.querySelectorAll('div, form, section')].filter(el => {
                    if (el.offsetWidth <= 0 || el.offsetHeight <= 0) return false;
                    const text = (el.innerText || '').toLowerCase();
                    const cls = (el.className || '').toString().toLowerCase();
                    const id = (el.id || '').toString().toLowerCase();
                    return (cls.includes('login') || cls.includes('auth') || id.includes('login') || text.includes('login with demo id') || text.includes('enter password'));
                });
                return modals.length > 0;
            }""")

            if is_login_modal_open:
                logging.warning("⚠️ Login modal is currently open on screen. Skipping deposit amount injection until authenticated.")
            else:
                amount_inputs = page.locator("input[name='amount'], input[name*='amount' i], input[placeholder*='amount' i], input[placeholder*='deposit' i]")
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

                        logging.info("Found visible deposit amount input! Filling 500...")
                        await inp.focus()
                        await inp.fill("")
                        await inp.type("500", delay=30)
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
                            return (name === 'amount' || name.toLowerCase().includes('amount') || ph.toLowerCase().includes('amount') || ph.toLowerCase().includes('deposit'));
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

        channel_selected = False
        try:
            channel_labels = page.locator(
                "label:has-text('Channel'), "
                "label:has(input[name='channel']), "
                "label:has(input[type='radio']), "
                "[class*='channel'] label, "
                ".checkmark"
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
                            if lbl_text:
                                existing_ch = forensic_store.setdefault("deposit_channels", [])
                                if lbl_text not in existing_ch:
                                    existing_ch.append(lbl_text)
                            break
                        except Exception as l_err:
                            logging.debug(f"Channel label click failed: {l_err}")

            if not channel_selected:
                channel_radio_inputs = page.locator("input[name='channel'], input[type='radio']")
                radio_count = await channel_radio_inputs.count()
                if radio_count > 0:
                    logging.info(f"Found {radio_count} channel radio inputs. Force clicking first...")
                    for ri in range(radio_count):
                        radio = channel_radio_inputs.nth(ri)
                        try:
                            await radio.click(force=True)
                            await page.wait_for_timeout(800)
                            channel_selected = True
                            break
                        except Exception as re_err:
                            logging.debug(f"Radio click failed: {re_err}")

            if not channel_selected:
                channel_card_locator = page.locator("div, span, li, button").filter(
                    has_text=re.compile(r"channel\s*[A-Z0-9]+|channel\s*(dq|bq|q|a|b|c|1|2|3)", re.IGNORECASE)
                )
                card_count = await channel_card_locator.count()
                if card_count > 0:
                    logging.info(f"Found {card_count} channel card elements. Clicking first...")
                    for ci in range(card_count):
                        card = channel_card_locator.nth(ci)
                        if await card.is_visible():
                            card_text = ((await card.inner_text()) or "").strip()[:60]
                            logging.info(f"Clicking channel card: '{card_text}'")
                            try:
                                await card.scroll_into_view_if_needed()
                                await card.click(force=True)
                                await page.wait_for_timeout(800)
                                channel_selected = True
                                existing_ch = forensic_store.setdefault("deposit_channels", [])
                                if card_text and card_text not in existing_ch:
                                    existing_ch.append(card_text)
                                break
                            except Exception:
                                pass

            if not channel_selected:
                logging.info("Channel radio fallback: using JS to select first radio...")
                try:
                    clicked_val = await page.evaluate("""() => {
                        const radios = [...document.querySelectorAll('input[name="channel"], input[type="radio"]')];
                        if (radios.length > 0) {
                            const r = radios[0];
                            r.click();
                            r.checked = true;
                            r.dispatchEvent(new Event('change', { bubbles: true }));
                            const lbl = r.closest('label') || r.parentElement;
                            if (lbl) lbl.click();
                            return (lbl ? lbl.innerText : r.value || 'unknown').trim().substring(0, 60);
                        }
                        return null;
                    }""")
                    if clicked_val:
                        logging.info(f"JS channel selection: '{clicked_val}'")
                        channel_selected = True
                        existing_ch = forensic_store.setdefault("deposit_channels", [])
                        if clicked_val not in existing_ch:
                            existing_ch.append(clicked_val)
                        await page.wait_for_timeout(800)
                except Exception as js_err:
                    logging.debug(f"JS channel select failed: {js_err}")

            if channel_selected:
                logging.info("✔ Deposit channel selected. Proceeding to Submit...")
            else:
                logging.warning("No deposit channel radio found — Submit may fail if channel is required.")

        except Exception as ch_err:
            logging.warning(f"Channel selection error: {ch_err}")

        await audit_form_before_submit(page, forensic_store)

        next_selectors = [
            ".submit_stake_btn12", "button:has-text('SUBMIT')",
            "button:has-text('Submit')", "button:has-text('Confirm')",
            "button:has-text('Recharge')", "button:has-text('Pay Now')",
            "button:has-text('Pay')", "button:has-text('Proceed')",
            "button:has-text('Next')", "button[type='submit']",
            "input[type='submit']", "a:has-text('Confirm')",
            "a:has-text('Submit')", "a:has-text('Recharge')",
            "a:has-text('Pay')", "[role='button']:has-text('SUBMIT')",
            "[role='button']:has-text('Submit')", "[role='button']:has-text('Confirm')",
            "[role='button']:has-text('Recharge')", ".van-button:has-text('Confirm')",
            ".van-button:has-text('Recharge')"
        ]

        for submit_attempt in range(3):
            logging.info(f"Submit attempt {submit_attempt + 1}/3...")

            submit_clicked = False
            for n_sel in next_selectors:
                n_loc = page.locator(n_sel)
                count = await n_loc.count()
                for idx in range(count):
                    btn = n_loc.nth(idx)
                    if not await btn.is_visible():
                        continue
                    btn_text = ((await btn.inner_text()) or "").strip().lower()
                    is_disabled = await btn.get_attribute("disabled")
                    if is_disabled is not None:
                        continue
                    if any(skip in btn_text for skip in ["history", "record", "turnover", "statement"]):
                        continue
                    logging.info(f"Clicking submit ({n_sel}: '{btn_text}')...")
                    try:
                        await btn.scroll_into_view_if_needed()
                        await page.wait_for_timeout(300)
                        await btn.click(force=True)
                        submit_clicked = True
                        break
                    except Exception as click_err:
                        logging.debug(f"Submit click error: {click_err}")
                if submit_clicked:
                    break

            if not submit_clicked:
                try:
                    await page.evaluate("""
                        () => {
                            const btns = [...document.querySelectorAll('button:not([disabled]), [role=button]:not([disabled])')]
                                .filter(b => /(confirm|submit|recharge|pay|deposit|proceed)/i.test(b.innerText || ''))
                                .filter(b => !/(history|record|turnover)/i.test(b.innerText || ''));
                            if (btns.length > 0) btns[0].click();
                        }
                    """)
                    submit_clicked = True
                    logging.info("JS fallback submit dispatched.")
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
                logging.info(f"✔ Submit attempt {submit_attempt + 1} succeeded (DOM changed).")
                break

            elif dom_result == "recovered":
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
                logging.warning("Submit stuck with no recoverable error. Moving to QR scan.")
                break

        logging.info("Scanning for QR code / bank details post-submit...")
        qr_found = False
        bank_found = False

        for poll_iter in range(12):
            await page.wait_for_timeout(1000)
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
                                "img[src*='qr' i]", "svg:has(path)"
                            ]
                            if not qr_found:
                                for qr_sel in qr_signals:
                                    qr_el = fr.locator(qr_sel).first
                                    if await qr_el.count() > 0 and await qr_el.is_visible():
                                        qr_found = True
                                        logging.info(f"✔ QR code detected ({qr_sel}) in frame/tab '{p.url}' after {poll_iter+1}s")
                                        forensic_store["qr_detected_post_submit"] = True
                                        try:
                                            await p.bring_to_front()
                                        except Exception:
                                            pass
                                        break

                            bank_kws = ["ifsc", "account no", "account number", "bank name",
                                        "vpa", "upi id", "@upi", "@okicici", "@ybl", "@paytm",
                                        "account holder", "beneficiary", "payee"]
                            if not bank_found and any(kw in fr_html for kw in bank_kws):
                                bank_found = True
                                logging.info(f"✔ Bank/UPI mule details detected in frame/tab '{p.url}' after {poll_iter+1}s")
                                forensic_store["bank_details_detected"] = True
                                try:
                                    await p.bring_to_front()
                                except Exception:
                                    pass

                        except Exception:
                            pass

                if qr_found or bank_found:
                    await page.wait_for_timeout(4000)
                    break

            except Exception as poll_err:
                logging.debug(f"Post-submit poll error: {poll_err}")

        if not qr_found and not bank_found:
            logging.warning("No QR/bank details detected. Scrolling for video usefulness.")
            try:
                await page.evaluate("window.scrollBy({ top: 300, behavior: 'smooth' })")
                await page.wait_for_timeout(1500)
                await page.evaluate("window.scrollBy({ top: -300, behavior: 'smooth' })")
                await page.wait_for_timeout(1500)
            except Exception:
                pass

    except Exception as e:
        logging.warning(f"Phase 4 Financial Navigation: {e}")
