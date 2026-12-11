import re
import random
import logging
from urllib.parse import urlparse
from playwright.async_api import Page
from crawler_engine.solvers import (
    solve_slider_puzzle,
    solve_graphic_captcha,
    wait_and_solve_altcha,
    close_popups,
    bypass_splash_screen,
    wait_for_rendering
)
from crawler_engine.omniparser_fallback import omniparser_click_by_intent

async def human_type(locator, text: str, min_delay_ms: int = 60, max_delay_ms: int = 140):
    """
    Types text into an input element character-by-character with randomized pauses,
    simulating realistic human keystrokes to prevent bot/anti-automation detection.
    """
    if not text:
        return
    await locator.focus()
    await locator.fill("")  # clear field
    await locator.page.wait_for_timeout(random.randint(100, 250))
    for char in str(text):
        await locator.type(char, delay=random.randint(min_delay_ms, max_delay_ms))
        if random.random() < 0.2:  # 20% chance of micro-pause
            await locator.page.wait_for_timeout(random.randint(120, 300))
    try:
        await locator.evaluate("""(el) => {
            const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value")?.set;
            if (nativeSetter) { nativeSetter.call(el, el.value); }
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
        }""")
    except Exception:
        pass


async def switch_login_tab(page: Page, tab_type: str = "account", search_scope=None) -> bool:
    """
    Switches between 'Phone/Mobile Login' and 'Account/User ID Login' tabs on lottery and gaming platforms.
    """
    scope = search_scope if search_scope is not None else page
    tab_patterns = {
        "account": re.compile(r"^\s*(user\s*id|account|member|username|id\s*login|user|账号)\s*$", re.IGNORECASE),
        "username": re.compile(r"^\s*(user\s*id|account|member|username|id\s*login|user|账号)\s*$", re.IGNORECASE),
        "userid": re.compile(r"^\s*(user\s*id|account|member|username|id\s*login|user|账号)\s*$", re.IGNORECASE),
        "phone": re.compile(r"^\s*(mobile\s*(no|number)?|phone\s*(no|number)?|mobile|phone|number|手机)\s*$", re.IGNORECASE),
        "mobile": re.compile(r"^\s*(mobile\s*(no|number)?|phone\s*(no|number)?|mobile|phone|number|手机)\s*$", re.IGNORECASE)
    }
    pattern = tab_patterns.get(tab_type.lower())
    if not pattern:
        return False
    try:
        tabs = scope.locator(".van-tab, [role='tab'], .tab-item, button, span, div, li, a").filter(has_text=pattern)
        count = await tabs.count()
        for i in range(count):
            tab = tabs.nth(i)
            if await tab.is_visible():
                text = (await tab.inner_text()).strip()
                if len(text) < 25:
                    logging.info(f"Switching login tab to '{tab_type}' ('{text}')...")
                    await tab.click()
                    await page.wait_for_timeout(600)
                    return True
    except Exception:
        pass
    return False


async def ensure_terms_and_agreements_checked(page: Page, search_scope=None) -> int:
    """
    Finds and checks all terms of service, legal age (18+), privacy policy,
    and agreement checkboxes/toggles in login and registration forms.
    Excludes mode-switch toggles (e.g. 'This is the account', 'This is the mobile phone').
    Handles native inputs (including CSS-hidden opacity:0 inputs), custom UI widgets, and label elements.
    """
    scope = search_scope if search_scope is not None else page
    checked_count = 0
    
    # 1. Direct JavaScript DOM pass (handles native & CSS-hidden checkboxes with event dispatch)
    try:
        js_checked = await scope.evaluate("""
            container => {
                let count = 0;
                const root = container || document;
                const checkboxes = root.querySelectorAll('input[type="checkbox"]');
                checkboxes.forEach(cb => {
                    const parentText = (cb.parentElement ? cb.parentElement.innerText : '').toLowerCase();
                    const labelText = (cb.id ? (root.querySelector(`label[for="${cb.id}"]`) || {}).innerText || '' : '').toLowerCase();
                    const combined = (parentText + ' ' + labelText + ' ' + (cb.name || '') + ' ' + (cb.id || '')).toLowerCase();
                    
                    // Strictly ignore mode switches (e.g. "This is the account", "This is the mobile phone")
                    const isModeSwitch = (combined.includes('account') && combined.includes('this is')) || 
                                         (combined.includes('mobile') && combined.includes('this is')) ||
                                         (combined.includes('phone') && combined.includes('this is'));
                    if (isModeSwitch) return;

                    if (!cb.checked) {
                        cb.checked = true;
                        cb.dispatchEvent(new Event('input', { bubbles: true }));
                        cb.dispatchEvent(new Event('change', { bubbles: true }));
                        if (cb.id) {
                            const label = root.querySelector(`label[for="${cb.id}"]`);
                            if (label) {
                                label.click();
                            }
                        }
                        const parentLabel = cb.closest('label');
                        if (parentLabel) {
                            parentLabel.click();
                        }
                        count++;
                    }
                });
                return count;
            }
        """)
        if js_checked > 0:
            logging.info(f"✔ [Checkbox Engine] Checked {js_checked} checkbox(es) via DOM dispatch.")
            checked_count += js_checked
    except Exception as e:
        logging.debug(f"DOM checkbox evaluation notice: {e}")

    # 2. Custom UI Checkbox Elements (Vant, Ant Design, Element, custom CSS divs/spans)
    custom_selectors = [
        '[role="checkbox"]:not([aria-checked="true"])',
        '.van-checkbox:not(.van-checkbox--checked)',
        '.ant-checkbox:not(.ant-checkbox-checked)',
        '.el-checkbox:not(.is-checked)',
        '.custom-checkbox:not(.checked)',
        '.checkbox:not(.checked)',
        '.check-box:not(.checked)',
        'span.checkmark',
        '.van-checkbox__icon',
        '.custom-control-label'
    ]
    for c_sel in custom_selectors:
        try:
            locs = scope.locator(c_sel)
            c_count = await locs.count()
            for i in range(c_count):
                el = locs.nth(i)
                if await el.is_visible():
                    txt = ((await el.inner_text()) or "").lower()
                    p_txt = ""
                    try:
                        p_txt = ((await el.evaluate("e => e.parentElement ? e.parentElement.innerText : ''")) or "").lower()
                    except Exception:
                        pass
                    combined = txt + " " + p_txt
                    if ("account" in combined and "this is" in combined) or ("mobile" in combined and "this is" in combined) or ("phone" in combined and "this is" in combined):
                        continue
                    logging.info(f"✔ [Checkbox Engine] Clicking custom checkbox widget: '{c_sel}'...")
                    await el.click(force=True)
                    checked_count += 1
                    await page.wait_for_timeout(150)
        except Exception:
            pass

    # 3. Label & Text-Based Agreement Checkboxes (Terms, Policy, Legal Age, Rules)
    agreement_keywords = re.compile(
        r"(terms|rules|policy|privacy|agree|legal\s*age|18\+|confirm|proceed|read\s*and|conditions|read)",
        re.IGNORECASE
    )
    try:
        labels = scope.locator("label, div, span, p").filter(has_text=agreement_keywords)
        l_count = await labels.count()
        for i in range(min(l_count, 6)):
            lbl = labels.nth(i)
            if await lbl.is_visible():
                txt = (await lbl.inner_text()).strip()
                low_txt = txt.lower()
                if ("account" in low_txt and "this is" in low_txt) or ("mobile" in low_txt and "this is" in low_txt):
                    continue
                if 4 < len(txt) < 180:
                    has_unchecked = await lbl.locator("input[type='checkbox']:not(:checked)").count() > 0
                    has_cb_role = await lbl.locator("[role='checkbox']").count() > 0
                    classes = (await lbl.get_attribute("class") or "").lower()
                    if has_unchecked or has_cb_role or "checkbox" in classes or "check" in classes:
                        logging.info(f"✔ [Checkbox Engine] Clicking agreement label: '{txt[:45]}...'")
                        await lbl.click(force=True)
                        checked_count += 1
                        await page.wait_for_timeout(150)
    except Exception:
        pass

    return checked_count


async def switch_from_register_to_login(page: Page) -> bool:
    """
    Detects if the page landed on a registration form and clicks the link to switch to login.
    """
    try:
        current_url = page.url.lower()
        if "#/register" in current_url:
            logging.info("Current URL has #/register. Navigating to #/login...")
            new_url = page.url.replace("#/register", "#/login")
            await page.goto(new_url, wait_until="domcontentloaded", timeout=10000)
            await page.wait_for_timeout(1000)
            return True

        if "#/signup" in current_url:
            logging.info("Current URL has #/signup. Navigating to #/login...")
            new_url = page.url.replace("#/signup", "#/login")
            await page.goto(new_url, wait_until="domcontentloaded", timeout=10000)
            await page.wait_for_timeout(1000)
            return True

        is_on_reg_route = any(k in current_url for k in ["/registration", "/register", "/signup", "/sign-up", "type=full_reg"])

        # Look for explicit switch-to-login links or headers
        switch_patterns = re.compile(
            r"^\s*(already have an account\??|have an account\??|already registered\??|already a member\??|log\s*in|login|sign\s*in|已有账号|已有账号，去登录|已有账号去登录)\s*$",
            re.IGNORECASE
        )

        # 1. Search inside registration forms or containers first if on a registration route
        if is_on_reg_route:
            reg_switches = page.locator("form, [class*='register'], [class*='registration']").locator("a, button, span, [role='button']").filter(has_text=switch_patterns)
            if await reg_switches.count() > 0:
                for i in range(await reg_switches.count()):
                    link = reg_switches.nth(i)
                    if await link.is_visible():
                        text = (await link.inner_text()).strip()
                        logging.info(f"Found in-form switch-to-login link on registration route: '{text}'. Clicking...")
                        await link.click()
                        await page.wait_for_timeout(1500)
                        return True

            # Also check header/navigation for dedicated Login trigger
            header_logins = page.locator("header, .header, [class*='nav']").locator("a, button, [role='button']").filter(
                has_text=re.compile(r"^\s*(log\s*in|login|sign\s*in)\s*$", re.IGNORECASE)
            )
            if await header_logins.count() > 0:
                for i in range(await header_logins.count()):
                    hl = header_logins.nth(i)
                    if await hl.is_visible():
                        htxt = (await hl.inner_text()).strip()
                        logging.info(f"Triggering header login link from registration route: '{htxt}'. Clicking...")
                        await hl.click()
                        await page.wait_for_timeout(1500)
                        return True

        # 2. General page-wide switch links
        switch_links = page.locator("a, button, span, [role='button']").filter(
            has_text=re.compile(r"(already have an account|have an account|already registered|已有账号|已有账号，去登录)", re.IGNORECASE)
        )
        count = await switch_links.count()
        for i in range(count):
            link = switch_links.nth(i)
            if await link.is_visible():
                text = (await link.inner_text()).strip()
                if len(text) < 45 and ("register" not in text.lower() or "already" in text.lower() or "have" in text.lower()):
                    logging.info(f"Found switch-to-login link: '{text}'. Clicking...")
                    await link.click()
                    await page.wait_for_timeout(1000)
                    return True
    except Exception as e:
        logging.debug(f"switch_from_register_to_login error: {e}")
    return False


async def phase_1_authentication(page: Page, creds: dict, otp_callback=None, state_callback=None, forensic_store: dict = None) -> bool:
    """
    Critical Phase: Robust authentication engine with multi-credential retries.
    """
    logging.info("Phase 1: Starting Enhanced Authentication...")
    if state_callback:
        state_callback("current_phase", "auth")

    try:
        initial_url = page.url
        initial_domain = urlparse(initial_url).netloc.replace("www.", "").lower()
        await wait_for_rendering(page, timeout_ms=8000)
        await bypass_splash_screen(page, wait_timeout=3.0)
        await close_popups(page)

        await switch_from_register_to_login(page)
        await close_popups(page)

        active_iframe = None
        for frame in page.frames:
            if frame != page.main_frame:
                try:
                    if await frame.locator("input[type='password'], input[name='password'], input[name='username'], input[type='email'], input[placeholder*='email' i], input[placeholder*='user' i]").count() > 0:
                        active_iframe = frame
                        logging.info(f"✔ Detected login inputs inside iframe: {frame.name or frame.url}")
                        break
                except Exception:
                    pass

        modal_locators = page.locator('.loginModal, [class*="loginModal"], [class*="login-modal"], [role="dialog"], .van-popup, .modal')
        modal_open = False
        if await modal_locators.count() > 0:
            for i in range(await modal_locators.count()):
                m = modal_locators.nth(i)
                if await m.is_visible() and await m.locator("input").count() > 0:
                    modal_open = True
                    break

        # Check if login inputs are already visible on screen (e.g. /login landing page)
        has_visible_login_inputs = False
        try:
            pw_cands = page.locator("input[type='password'], input[name='password'], input[placeholder*='password' i]")
            for pwi in range(await pw_cands.count()):
                if await pw_cands.nth(pwi).is_visible():
                    has_visible_login_inputs = True
                    logging.info("✔ Visible login password input already present on screen. Skipping header trigger sweep.")
                    break
        except Exception:
            pass

        if not modal_open and not active_iframe and not has_visible_login_inputs:
            header_selectors = [
                "h2:has-text('LOGIN')", "h2:has-text('Login')", "h2:has-text('Log In')",
                "h1:has-text('LOGIN')", "h1:has-text('Login')", "h1:has-text('Log In')",
                "h3:has-text('LOGIN')", "h3:has-text('Login')", "h3:has-text('Log In')",
                "header h2", ".header h2",
                "header [class*='login' i]", ".header [class*='login' i]",
                "[class*='header'] [class*='login' i]",
                "[class*='nav'] [class*='login' i]",
                ".site-header a[href*='login']",
                ".buttons__login_bar--login",
                "a[href*='/login']",
                ".nav-btn.login", ".nav-btn:has-text('Log in')", ".nav-btn:has-text('Login')",
                "button:has-text('Log In')", "button:has-text('Log in')", "button:has-text('Login')",
                "a:has-text('Log In')", "a:has-text('Log in')", "a:has-text('Login')",
                "div.login", "div[class*='login-btn' i]", "div[class*='loginBtn' i]",
                "span:text-is('Log In')", "span:text-is('Log in')", "span:text-is('Login')",
                "div:text-is('Log In')", "div:text-is('Log in')", "div:text-is('Login')",
                "[role='button']:has-text('Log In')", "[role='button']:has-text('Login')",
                "div:has-text('Log In')", "div:has-text('Log in')", "div:has-text('Login')"
            ]
            clicked_login_header = False
            for sel in header_selectors:
                cands = page.locator(sel)
                c_count = await cands.count()
                for i in range(c_count):
                    cand = cands.nth(i)
                    if await cand.is_visible():
                        btn_text = (await cand.inner_text()).strip()
                        btn_txt_lower = btn_text.lower()

                        # Check for composite parent containers (containing both register and login)
                        has_reg = any(r in btn_txt_lower for r in ["register", "regist", "signup", "sign up", "join"])
                        has_log = any(l in btn_txt_lower for l in ["login", "log in", "signin", "sign in"])
                        if has_reg and has_log:
                            # Target the specific child login button inside the composite container
                            try:
                                child_login = cand.locator("a, button, span, div, [role='button']").filter(
                                    has_text=re.compile(r"^\s*(log\s*in|login|sign\s*in)\s*$", re.IGNORECASE)
                                ).first
                                if await child_login.count() > 0 and await child_login.is_visible():
                                    cand = child_login
                                    btn_text = (await cand.inner_text()).strip()
                                else:
                                    continue
                            except Exception:
                                continue

                        # Prioritize real seed credentials over demo login when creds are available
                        if "demo" in btn_text.lower() and (creds.get("username") or creds.get("username_val") or creds.get("mobile")):
                            continue
                        if 1 < len(btn_text) < 40 and any(k in btn_text.lower() for k in ["log in", "login", "sign in"]):
                            logging.info(f"Found visible header login trigger ('{btn_text}' via {sel}). Clicking...")
                            await cand.click(force=True)
                            await page.wait_for_timeout(2500)
                            clicked_login_header = True
                            for frame in page.frames:
                                if frame != page.main_frame:
                                    try:
                                        if await frame.locator("input[type='password'], input[name='password'], input[name='username'], input[type='email'], input[placeholder*='email' i], input[placeholder*='user' i]").count() > 0:
                                            active_iframe = frame
                                            logging.info(f"✔ Detected iframe after click: {frame.name or frame.url}")
                                            break
                                    except Exception:
                                        pass
                            break
                if modal_open or active_iframe or clicked_login_header:
                    break

            if not clicked_login_header and not modal_open and not active_iframe:
                try:
                    exact_login_els = page.locator("h1, h2, h3, h4, h5, h6, button, a, div, span").filter(
                        has_text=re.compile(r"^\s*(login|log\s*in|sign\s*in)\s*$", re.IGNORECASE)
                    )
                    for idx in range(await exact_login_els.count()):
                        el = exact_login_els.nth(idx)
                        if await el.is_visible():
                            txt = (await el.inner_text()).strip()
                            logging.info(f"Found exact text login trigger ('{txt}'). Clicking...")
                            await el.click(force=True)
                            await page.wait_for_timeout(2500)
                            clicked_login_header = True
                            break
                except Exception as ex_e:
                    logging.debug(f"Exact login scan notice: {ex_e}")

            # Visual AI Fallback (OmniParser): attempt visual Login trigger before brute-force route probes
            if not clicked_login_header and not modal_open and not active_iframe and await page.locator("input:not([type='hidden'])").count() == 0:
                omni_login = await omniparser_click_by_intent(page, "login", forensic_store=forensic_store)
                if omni_login:
                    clicked_login_header = True
                    for frame in page.frames:
                        if frame != page.main_frame:
                            try:
                                if await frame.locator("input[type='password'], input[name='password'], input[name='username'], input[type='email']").count() > 0:
                                    active_iframe = frame
                                    break
                            except Exception:
                                pass

            # If still on home page and no input is found, attempt direct route navigation
            if not modal_open and not active_iframe and await page.locator("input:not([type='hidden'])").count() == 0:
                cur_url = page.url
                base_url = cur_url.split("#")[0].rstrip("/")
                login_routes = [
                    base_url + "/login",
                    base_url + "/#/login",
                    base_url + "/user/login",
                    base_url + "/#/user/login",
                    base_url + "/account/login"
                ]
                route_landed = False
                for login_route in login_routes:
                    logging.info(f"No on-screen login inputs found. Probing direct login route: {login_route}")
                    try:
                        await page.goto(login_route, wait_until="domcontentloaded", timeout=8000)
                        await page.wait_for_timeout(2000)
                        if await page.locator("input[type='password'], input[placeholder*='password' i], input[type='number'], input[type='tel']").count() > 0:
                            logging.info(f"✔ Successfully landed on login route: {login_route}")
                            route_landed = True
                            break
                    except Exception as route_e:
                        logging.debug(f"Direct login route attempt notice: {route_e}")

                if not route_landed and page.url != cur_url:
                    try:
                        logging.info(f"Direct login route probes failed or hit 404. Reverting from '{page.url}' back to '{cur_url}'...")
                        await page.goto(cur_url, wait_until="domcontentloaded", timeout=8000)
                        await page.wait_for_timeout(1500)
                    except Exception as rev_e:
                        logging.debug(f"Login route revert notice: {rev_e}")

        active_modal = None
        for m_sel in ['.loginModal', '[class*="loginModal"], [class*="login-modal"]', '[role="dialog"]', '.van-popup', '.modal']:
            m_cands = page.locator(m_sel)
            c_count = await m_cands.count()
            for c_i in range(c_count):
                m_cand = m_cands.nth(c_i)
                if await m_cand.is_visible() and await m_cand.locator("input").count() > 0:
                    active_modal = m_cand
                    break
            if active_modal:
                break

        search_scope = active_iframe if active_iframe else (active_modal if active_modal else page)

        mobile_val = creds.get("mobile")
        account_id_val = creds.get("account_id")
        username_val = creds.get("username_val") or creds.get("account_id") or creds.get("username")
        nickname_val = creds.get("nickname") or creds.get("username_val")
        email_val = creds.get("email") or creds.get("email_id")
        password_val = creds.get("password") or "Shinchan@2001"

        if account_id_val:
            account_id_val = re.sub(r"\s*\(.*?\)", "", str(account_id_val)).strip()
        if username_val:
            username_val = re.sub(r"\s*\(.*?\)", "", str(username_val)).strip()
        if nickname_val:
            nickname_val = re.sub(r"\s*\(.*?\)", "", str(nickname_val)).strip()
        if email_val:
            email_val = re.sub(r"\s*\(.*?\)", "", str(email_val)).strip()
        if mobile_val:
            raw_m = str(mobile_val).strip()
            if raw_m.lower() in ["na", "n/a", "none", "null", "-", "no", "nan", "nil", "undefined", "0"]:
                mobile_val = None
            elif len(re.sub(r"\D", "", raw_m)) < 7:
                mobile_val = None
            else:
                mobile_val = raw_m

        is_internal_member_code = bool(account_id_val and re.match(r"^member\w+", str(account_id_val), re.IGNORECASE))

        async def submit_credentials_attempt(target_id: str, is_mobile_attempt: bool) -> bool:
            try:
                # Dynamically resolve search scope (modal or page)
                current_scope = search_scope
                try:
                    if current_scope != page and hasattr(current_scope, "count") and await current_scope.count() == 0:
                        current_scope = page
                except Exception:
                    current_scope = page

                if is_mobile_attempt:
                    await switch_login_tab(page, "mobile", current_scope)
                else:
                    await switch_login_tab(page, "account", current_scope)
                await page.wait_for_timeout(600)

                # Form-level mode switches (e.g., "This is the mobile phone number" vs "This is the account")
                try:
                    if is_mobile_attempt:
                        mob_toggle = current_scope.locator("label, div, span, p").filter(
                            has_text=re.compile(r"^\s*(this is the mobile|mobile phone number|phone number|手机号?)\s*$", re.IGNORECASE)
                        )
                        if await mob_toggle.count() > 0 and await mob_toggle.first.is_visible():
                            await mob_toggle.first.click(force=True)
                            await page.wait_for_timeout(200)
                    else:
                        acct_toggle = current_scope.locator("label, div, span, p").filter(
                            has_text=re.compile(r"^\s*(this is the account|account login|profile login|账号)\s*$", re.IGNORECASE)
                        )
                        if await acct_toggle.count() > 0 and await acct_toggle.first.is_visible():
                            await acct_toggle.first.click(force=True)
                            await page.wait_for_timeout(200)
                except Exception:
                    pass

                user_selectors = []
                if is_mobile_attempt:
                    user_selectors.extend([
                        'input[placeholder*="phone number" i]:not([readonly])',
                        'input[placeholder*="mobile" i]:not([readonly])',
                        'input[placeholder*="phone" i]:not([readonly])',
                        'input[name="userNumber"]',
                        'input[name*="usernumber" i]',
                        'input[name="mobile"]',
                        'input[name*="mobile" i]',
                        'input[name="phone"]',
                        'input[name*="phone" i]',
                        'input[type="tel"]:not([readonly])',
                        'input[type="number"]:not([readonly])',
                        '.van-field__control[type="tel"]',
                        '.van-field__control[type="text"]',
                        'input[placeholder*="number" i]:not([placeholder*="+91"]):not([placeholder*="+"]):not([readonly])',
                        'input[placeholder*="telephone" i]:not([readonly])'
                    ])
                else:
                    user_selectors.extend([
                        'input[name="userEmail"]',
                        'input[name*="useremail" i]',
                        'input[type="email"]',
                        'input[name*="email" i]',
                        'input[placeholder*="email" i]',
                        'input[placeholder*="e-mail" i]',
                        'input#username',
                        'input[name="username"]',
                        'input[name*="user" i]:not([placeholder*="+91"])',
                        'input[name*="login" i]',
                        'input[placeholder*="user" i]',
                        'input[placeholder*="login" i]',
                        'input[placeholder*="ccount" i]',
                        'input[placeholder*="member" i]',
                        '.van-field__control[type="text"]'
                    ])

                user_selectors.extend([
                    'input#username',
                    'input[name="username"]',
                    'input[name="userNumber"]',
                    'input[type="text"]:not([placeholder*="search" i]):not([placeholder*="+91"]):not([readonly])',
                    'input:not([type="password"]):not([type="checkbox"]):not([type="hidden"]):not([placeholder*="search" i]):not([placeholder*="+91"]):not([readonly])'
                ])

                user_input = None
                for selector in user_selectors:
                    for test_scope in [current_scope, page]:
                        locs = test_scope.locator(selector)
                        count = await locs.count()
                        for i in range(count):
                            cand = locs.nth(i)
                            if await cand.is_visible():
                                # Prevent Country Dial-Code Dropdown / Prefix Box Hijack
                                try:
                                    is_readonly = (await cand.get_attribute("readonly")) is not None
                                    is_disabled = (await cand.get_attribute("disabled")) is not None
                                    val = ((await cand.input_value()) or "").strip()
                                    aria_label = ((await cand.get_attribute("aria-label")) or "").lower()
                                    ph = ((await cand.get_attribute("placeholder")) or "").lower()

                                    if is_disabled:
                                        continue

                                    if is_mobile_attempt:
                                        if is_readonly and ("+91" in val or "91" in val or "+" in val or "country" in aria_label or "code" in aria_label):
                                            logging.debug(f"Skipping readonly country code prefix widget ({val})")
                                            continue
                                        if val in ["+91", "91", "+", "+1", "+44", "+86", "+84"] and ph in ["", "+91", "91", "+"]:
                                            logging.debug(f"Skipping static country dial-code input ({val})")
                                            continue
                                        if "country" in aria_label or "dial" in aria_label:
                                            continue
                                except Exception:
                                    pass

                                user_input = cand
                                break
                        if user_input:
                            break
                    if user_input:
                        break

                # Explicit Compound / Split Phone Input Sibling Fallback
                if is_mobile_attempt and not user_input:
                    split_selectors = [
                        ".country-select ~ input:not([type='checkbox']):not([type='radio']):not([type='hidden']), [class*='country'] ~ input:not([type='checkbox']):not([type='radio']):not([type='hidden']), [class*='prefix'] ~ input:not([type='checkbox']):not([type='radio']):not([type='hidden']), [class*='dial'] ~ input:not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        "div:has(span:has-text('+91')) input:not([value*='+91']):not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        "div:has(div:has-text('+91')) input:not([value*='+91']):not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        "div:has(span:has-text('+')) input:not([value*='+']):not([readonly]):not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        ".van-field:has(.van-field__left-icon) input:not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        "div[class*='phone'] input:not([readonly]):not([type='checkbox']):not([type='radio']):not([type='hidden'])",
                        "div[class*='mobile'] input:not([readonly]):not([type='checkbox']):not([type='radio']):not([type='hidden'])"
                    ]
                    for s_sel in split_selectors:
                        try:
                            s_locs = current_scope.locator(s_sel)
                            s_count = await s_locs.count()
                            for s_i in range(s_count):
                                s_cand = s_locs.nth(s_i)
                                if await s_cand.is_visible() and (await s_cand.get_attribute("readonly")) is None:
                                    cand_type = ((await s_cand.get_attribute("type")) or "text").lower()
                                    if cand_type in ["checkbox", "radio", "hidden", "submit", "button", "file"]:
                                        continue
                                    logging.info(f"✔ [Compound Phone Resolver] Found subscriber number input via split selector: {s_sel}")
                                    user_input = s_cand
                                    break
                            if user_input:
                                break
                        except Exception:
                            pass

                if not user_input:
                    logging.warning(f"Could not locate identifier input field for target '{target_id}'.")
                    return False

                formatted_id = target_id
                if not is_mobile_attempt:
                    try:
                        p_attr = (await user_input.get_attribute("placeholder") or "").lower()
                        n_attr = (await user_input.get_attribute("name") or "").lower()
                        t_attr = (await user_input.get_attribute("type") or "").lower()
                        id_attr = (await user_input.get_attribute("id") or "").lower()
                        asks_email = any("email" in s or "mail" in s for s in [p_attr, n_attr, t_attr, id_attr])
                        if asks_email and email_val and "@" in str(email_val):
                            logging.info(f"💡 Input field asks for Email (placeholder='{p_attr}'). Overriding target identifier '{target_id}' -> Email '{email_val}'")
                            formatted_id = email_val
                    except Exception as attr_err:
                        logging.debug(f"Could not read field attributes: {attr_err}")

                logging.info(f"Injecting identifier ({formatted_id}) [mobile_attempt={is_mobile_attempt}] in human-like cadence...")
                await human_type(user_input, formatted_id, min_delay_ms=70, max_delay_ms=130)

                pass_input = None
                for test_scope in [current_scope, page]:
                    pass_locs = test_scope.locator('input#password, input[name="password"], input[type="password"], input[placeholder*="password" i]')
                    for p_idx in range(await pass_locs.count()):
                        p_cand = pass_locs.nth(p_idx)
                        if await p_cand.is_visible():
                            pass_input = p_cand
                            break
                    if pass_input:
                        break

                if not pass_input:
                    # 2-Step Login Traversal: check for Next / Continue / Proceed buttons
                    for test_scope in [current_scope, page]:
                        next_btns = test_scope.locator("button, input[type='button'], a, div[role='button']").filter(
                            has_text=re.compile(r"^\s*(next|continue|proceed|下一步|继续)\s*$", re.IGNORECASE)
                        )
                        if await next_btns.count() > 0:
                            for n_i in range(await next_btns.count()):
                                n_cand = next_btns.nth(n_i)
                                if await n_cand.is_visible():
                                    logging.info("2-Step Login detected: Clicking 'Next'/'Continue' button to reveal password step...")
                                    await n_cand.click()
                                    await page.wait_for_timeout(1000)
                                    pass_locs = page.locator('input#password, input[name="password"], input[type="password"], input[placeholder*="password" i]')
                                    for p_idx in range(await pass_locs.count()):
                                        p_cand = pass_locs.nth(p_idx)
                                        if await p_cand.is_visible():
                                            pass_input = p_cand
                                            break
                                    break
                        if pass_input:
                            break

                if pass_input:
                    logging.info("Injecting password in human-like cadence...")
                    await human_type(pass_input, password_val, min_delay_ms=70, max_delay_ms=130)
                else:
                    logging.info("Password field not matched by type='password'. Using Tab navigation...")
                    await page.keyboard.press("Tab")
                    await page.wait_for_timeout(random.randint(200, 400))
                    for p_char in str(password_val):
                        await page.keyboard.type(p_char, delay=random.randint(70, 130))
                        if random.random() < 0.2:
                            await page.wait_for_timeout(random.randint(100, 200))

                await page.wait_for_timeout(random.randint(300, 500))

                captcha_code = await solve_graphic_captcha(page)
                if captcha_code:
                    captcha_input_selectors = [
                        'input[placeholder*="captcha" i]',
                        'input[placeholder*="verify" i]',
                        'input[placeholder*="verification" i]',
                        'input[placeholder*="code" i]',
                        'input[name*="captcha" i]',
                        'input[name*="verify" i]',
                        'input[name*="code" i]',
                        '.van-field input[placeholder*="code" i]'
                    ]
                    for c_sel in captcha_input_selectors:
                        c_loc = search_scope.locator(c_sel).first
                        if await c_loc.count() > 0 and await c_loc.is_visible():
                            logging.info(f"Filling graphic captcha ({captcha_code}) into {c_sel} in human-like cadence...")
                            await human_type(c_loc, captcha_code, min_delay_ms=60, max_delay_ms=120)
                            break

                # Ensure all terms, legal age (18+), and privacy agreement checkboxes are checked
                await ensure_terms_and_agreements_checked(page, search_scope)

                # Synchronize and solve any ALTCHA WebAssembly Proof-of-Work challenge
                await wait_and_solve_altcha(page, search_scope=search_scope, timeout_sec=8.0)

                await page.wait_for_timeout(random.randint(300, 600))

                submit_selectors = [
                    "#insideLoginSubmitClick",
                    "[id*='LoginSubmit' i]",
                    "[id*='loginSubmit' i]",
                    "[id*='login_submit' i]",
                    "#login-btn-id",
                    ".login-btn1",
                    ".ui-button--primary",
                    ".ui-button:has-text('Login')",
                    ".ui-button:has-text('Log in')",
                    ".van-button--primary",
                    ".van-button:has-text('Login')",
                    ".van-button:has-text('Log in')",
                    "button[type='submit']",
                    "input[type='submit']",
                    "button:text-is('Login')",
                    "button:text-is('Log in')",
                    "button:text-is('Log In')",
                    "button:text-is('LOGIN')",
                    "button:has-text('Login')",
                    "button:has-text('LOGIN')",
                    "button:has-text('Log in')",
                    "button:has-text('Sign In')",
                    "button:has-text('Submit')",
                    "button:has-text('Confirm')",
                    "button:has-text('登录')",
                    ".login-btn",
                    ".submit-btn",
                    "[role='button']:has-text('Login')",
                    "[role='button']:has-text('Log in')"
                ]

                submit_btn = None
                for _ in range(12):
                    for s_sel in submit_selectors:
                        locs = search_scope.locator(s_sel)
                        count = await locs.count()
                        for i in range(count):
                            cand = locs.nth(i)
                            if await cand.is_visible() and not await cand.is_disabled():
                                btn_txt = ((await cand.inner_text()) or "").strip().lower()
                                if any(x in btn_txt for x in ["password login", "code login", "quick login", "register"]):
                                    continue
                                submit_btn = cand
                                break
                        if submit_btn:
                            break
                    if submit_btn:
                        break
                    await page.wait_for_timeout(250)

                if not submit_btn:
                    for s_sel in submit_selectors:
                        locs = search_scope.locator(s_sel)
                        count = await locs.count()
                        for i in range(count):
                            cand = locs.nth(i)
                            if await cand.is_visible():
                                btn_txt = ((await cand.inner_text()) or "").strip().lower()
                                if any(x in btn_txt for x in ["password login", "code login", "quick login", "register"]):
                                    continue
                                submit_btn = cand
                                break
                        if submit_btn:
                            break

                if submit_btn:
                    logging.info("Submitting login form via primary click...")
                    clicked = False
                    # 1. Primary: Clean human-like Playwright click
                    try:
                        await submit_btn.click(timeout=3000)
                        clicked = True
                    except Exception as click_err:
                        logging.debug(f"Direct click notice: {click_err}")

                    # 2. Fallback: Coordinate bounding-box click if direct click was obscured
                    if not clicked:
                        try:
                            box = await submit_btn.bounding_box()
                            if box:
                                await page.mouse.click(box['x'] + box['width'] / 2, box['y'] + box['height'] / 2)
                                clicked = True
                        except Exception as mouse_err:
                            logging.debug(f"Bounding box mouse click notice: {mouse_err}")

                    # 3. Final Fallback: Single synthetic DOM click
                    if not clicked:
                        try:
                            await submit_btn.evaluate("""btn => {
                                btn.removeAttribute('disabled');
                                btn.click();
                            }""")
                            clicked = True
                        except Exception as eval_err:
                            logging.debug(f"DOM click fallback notice: {eval_err}")
                else:
                    omni_submit = await omniparser_click_by_intent(page, "login_submit", forensic_store=forensic_store)
                    if not omni_submit:
                        logging.info("Submitting login form via Enter on password input...")
                        if pass_input and await pass_input.count() > 0:
                            await pass_input.press("Enter")
                        else:
                            await page.keyboard.press("Enter")

                # Post-submit validation interception: if a tooltip or error toast appears, retry immediately
                await page.wait_for_timeout(800)
                validation_tooltips = page.locator("[role='tooltip'], .tooltip, .van-toast, [class*='tooltip'], [class*='popover'], .toast, .alert, .el-message, [class*='toast']").filter(
                    has_text=re.compile(r"(check\s*this\s*box|agree|terms|rules|legal\s*age|proceed|something\s*went\s*wrong|try\s*again|altcha)", re.IGNORECASE)
                )
                if await validation_tooltips.count() > 0 and await validation_tooltips.first.is_visible():
                    err_txt = (await validation_tooltips.first.inner_text()).strip()
                    logging.info(f"⚠️ Detected post-submit validation/rejection notice ('{err_txt}'). Re-checking agreements & re-solving ALTCHA PoW...")
                    await ensure_terms_and_agreements_checked(page, search_scope)
                    await wait_and_solve_altcha(page, search_scope=search_scope, timeout_sec=8.0)
                    if submit_btn and await submit_btn.is_visible():
                        await submit_btn.click(force=True)
                    elif pass_input and await pass_input.count() > 0:
                        await pass_input.press("Enter")

                slider_res = await solve_slider_puzzle(page, search_scope)
                if slider_res and forensic_store is not None:
                    forensic_store["slider_solved"] = True

                if creds.get("otp_required") and otp_callback:
                    await page.wait_for_timeout(1500)
                    # Trigger Send OTP / Get Code button if visible
                    send_otp_btns = search_scope.locator("button, a, span").filter(
                        has_text=re.compile(r"^\s*(send\s*(otp|code)?|get\s*(otp|code)?|resend|获取验证码|发送验证码)\s*$", re.IGNORECASE)
                    )
                    if await send_otp_btns.count() > 0:
                        for s_i in range(await send_otp_btns.count()):
                            s_cand = send_otp_btns.nth(s_i)
                            if await s_cand.is_visible() and not await s_cand.is_disabled():
                                logging.info("Clicking 'Send OTP' / 'Get Code' trigger button...")
                                await s_cand.click()
                                await page.wait_for_timeout(1500)
                                break

                    otp_selectors = [
                        'input[placeholder*="otp" i]', 'input[name*="otp" i]',
                        'input[placeholder*="sms" i]', 'input[name*="sms" i]',
                        'input[placeholder*="verification code" i]',
                        'input[name*="verifycode" i]', 'input[name*="vcode" i]',
                        'input[autocomplete="one-time-code"]', '.van-password-input', '.otp-input'
                    ]
                    has_otp_field = False
                    for o_sel in otp_selectors:
                        o_loc = page.locator(o_sel).first
                        if await o_loc.count() > 0 and await o_loc.is_visible():
                            tag_id = (await o_loc.get_attribute("id") or "").lower()
                            tag_name = (await o_loc.get_attribute("name") or "").lower()
                            if tag_id not in ["username", "password"] and tag_name not in ["username", "password"]:
                                has_otp_field = True
                                break

                    if has_otp_field:
                        logging.info("Site requires OTP and input field is visible. Signalling dashboard/investigator...")
                        otp_code = await otp_callback()
                        if otp_code:
                            logging.info(f"Received OTP ({otp_code}). Injecting...")
                            for o_sel in otp_selectors:
                                o_loc = page.locator(o_sel).first
                                if await o_loc.count() > 0 and await o_loc.is_visible():
                                    await o_loc.fill(otp_code)
                                    break
                            verify_btn = page.locator("button").filter(
                                has_text=re.compile(r"(verify|submit|confirm|login|确定)", re.IGNORECASE)
                            ).first
                            if await verify_btn.count() > 0 and await verify_btn.is_visible():
                                await verify_btn.click()
                    else:
                        logging.info("OTP marked in seed accounts, but no OTP input prompt appeared on screen. Proceeding directly.")

                return True
            except Exception as ex:
                logging.warning(f"Error during submit_credentials_attempt: {ex}")
                return False

        async def check_login_status(timeout_ms: int = 5000) -> bool:
            for _ in range(int(timeout_ms / 500)):
                await page.wait_for_timeout(500)

                post_login_indicators = page.locator("a, button, span, div").filter(
                    has_text=re.compile(r"^\s*(deposit(\s*now)?|wallet|recharge|balance|bal\s*:|withdraw|profile|logout|my account)\s*$", re.IGNORECASE)
                )
                if await post_login_indicators.count() > 0 and await post_login_indicators.first.is_visible():
                    ind_text = (await post_login_indicators.first.inner_text()).strip()
                    logging.info(f"✔ Successfully logged in! Post-login indicator detected: '{ind_text}'")
                    return True

                curr_url = page.url.lower()
                if any(x in curr_url for x in ["/deposit", "/wallet", "/user", "/member", "/profile", "/dashboard"]):
                    logging.info(f"✔ Successfully logged in! Authenticated URL detected: {page.url}")
                    return True

                curr_dom = urlparse(page.url).netloc.replace("www.", "").lower()
                if curr_dom and initial_domain and curr_dom != initial_domain and "login" not in curr_url:
                    logging.info(f"✔ Successfully logged in! Detected domain redirection to exchange platform: {page.url} (from {initial_domain} to {curr_dom})")
                    if forensic_store is not None:
                        forensic_store["redirected_exchange_domain"] = curr_dom
                        forensic_store["domain_transition"] = {
                            "initial_domain": initial_domain,
                            "redirected_domain": curr_dom,
                            "entry_url": page.url,
                            "post_auth_url": page.url,
                            "transition_detected": True,
                            "technical_observation": f"Post-login cross-domain redirection detected: User entered via marketing front-door '{initial_domain}', and session transitioned to live backend exchange engine '{curr_dom}'."
                        }
                    return True

                error_toast = page.locator(".van-toast--fail, .van-toast--text, [role='alert'], .el-message--error, .ant-message-error, .toast-error, .error-message, .alert-danger")
                if await error_toast.count() > 0 and await error_toast.first.is_visible():
                    err_txt = (await error_toast.first.inner_text()).strip()
                    if any(w in err_txt.lower() for w in ["locked", "disabled", "error: 116", "error 116", "frozen", "banned", "account lock"]):
                        logging.error(f"Fatal Account Lockout Detected: '{err_txt}'. Aborting all retries.")
                        raise RuntimeError(f"ACCOUNT_LOCKED: {err_txt}")
                    if any(w in err_txt.lower() for w in ["invalid", "error", "incorrect", "not found", "wrong", "fail", "does not exist"]):
                        logging.warning(f"Login rejection/error toast visible: '{err_txt}'")
                        return False

            modal_pw = page.locator("input[type='password']")
            if await modal_pw.count() > 0 and await modal_pw.first.is_visible():
                return False

            return True

        def is_pure_mobile(v: str) -> bool:
            clean = re.sub(r"^\+?91", "", str(v).strip())
            return clean.isdigit() and len(clean) >= 10

        alt_candidates = []
        if account_id_val and not is_internal_member_code:
            clean_acct = re.sub(r"\s*\(.*?\)", "", str(account_id_val)).strip()
            if clean_acct and clean_acct not in alt_candidates and not is_pure_mobile(clean_acct):
                alt_candidates.append(clean_acct)

        if username_val:
            clean_uname = re.sub(r"\s*\(.*?\)", "", str(username_val)).strip()
            if clean_uname and clean_uname not in alt_candidates and not is_pure_mobile(clean_uname):
                alt_candidates.append(clean_uname)

        if nickname_val:
            clean_nick = re.sub(r"\s*\(.*?\)", "", str(nickname_val)).strip()
            if clean_nick and clean_nick not in alt_candidates and not is_pure_mobile(clean_nick):
                alt_candidates.append(clean_nick)

        if email_val:
            clean_em = re.sub(r"\s*\(.*?\)", "", str(email_val)).strip()
            if clean_em and clean_em not in alt_candidates:
                alt_candidates.append(clean_em)

        # Build Non-Destructive Mobile Candidates Queue
        mobile_candidates = []
        if mobile_val:
            raw_mob = str(mobile_val).strip()
            clean_digits = re.sub(r"\D", "", raw_mob)
            if raw_mob.lower() not in ["na", "n/a", "none", "null", "-", "no", "nan", "nil", "undefined"] and len(clean_digits) >= 7:
                clean_10 = re.sub(r"^91", "", clean_digits).strip() if len(clean_digits) == 12 and clean_digits.startswith("91") else clean_digits
                if len(clean_10) == 10:
                    mobile_candidates = [
                        (clean_10, "10-digit clean"),
                        ("91" + clean_10, "12-digit with 91"),
                        ("+91" + clean_10, "12-digit with +91")
                    ]
                else:
                    mobile_candidates = [(raw_mob, "raw mobile")]

        # Dynamic Field Inspection: Check if the visible login field expects Username or Mobile
        field_prefers_username = False
        try:
            sample_inp = search_scope.locator(
                "input:not([type='password']):not([type='hidden']):not([type='checkbox']):not([readonly])"
            ).first
            if await sample_inp.count() > 0 and await sample_inp.is_visible():
                inp_ph = ((await sample_inp.get_attribute("placeholder")) or "").lower()
                inp_name = ((await sample_inp.get_attribute("name")) or "").lower()
                inp_id = ((await sample_inp.get_attribute("id")) or "").lower()
                inp_type = ((await sample_inp.get_attribute("type")) or "").lower()
                parent_txt = ""
                try:
                    parent_txt = ((await sample_inp.locator("xpath=..").inner_text()) or "").lower()
                except Exception:
                    pass
                combined_meta = f"{inp_ph} {inp_name} {inp_id} {inp_type} {parent_txt}"
                if any(w in combined_meta for w in ["username", "user name", "account", "login id", "member id"]):
                    if not any(w in combined_meta for w in ["mobile", "phone", "cell", "+91"]):
                        field_prefers_username = True
                        logging.info(f"UI field strongly prefers Username/Account ID: '{combined_meta.strip()[:60]}'")
        except Exception as det_err:
            logging.debug(f"Field preference detection notice: {det_err}")

        # Execute candidate login attempts according to form preference
        async def try_mobile_candidates() -> bool:
            for cand_mob, desc in mobile_candidates:
                logging.info(f"⭐ [Mobile Candidate: {desc}] Attempting login with: {cand_mob}...")
                submitted = await submit_credentials_attempt(cand_mob, is_mobile_attempt=True)
                if submitted:
                    logged_in = await check_login_status(timeout_ms=5000)
                    if logged_in:
                        logging.info(f"✔ Mobile login succeeded with [{desc}]: {cand_mob}!")
                        return True
                    else:
                        logging.warning(f"[Mobile Candidate: {desc}] Login unconfirmed/failed for {cand_mob}. Trying next candidate...")
            return False

        async def try_alt_candidates() -> bool:
            for cand_id in alt_candidates:
                logging.info(f"🔄 [Priority Candidate ID] Attempting login with: '{cand_id}'...")
                fb_submitted = await submit_credentials_attempt(cand_id, is_mobile_attempt=False)
                if fb_submitted:
                    fb_logged_in = await check_login_status(timeout_ms=5000)
                    if fb_logged_in:
                        logging.info(f"✔ [Priority Candidate ID] Successfully logged in with: '{cand_id}'!")
                        return True
                    else:
                        logging.warning(f"[Priority Candidate ID] Candidate ID '{cand_id}' login failed.")
            return False

        if field_prefers_username and alt_candidates:
            logging.info("Field asks for Username: Testing alphanumeric candidate IDs first...")
            if await try_alt_candidates():
                return True
            if mobile_candidates:
                logging.info("Alphanumeric IDs unconfirmed. Falling back to mobile candidates...")
                if await try_mobile_candidates():
                    return True
        else:
            if mobile_candidates:
                if await try_mobile_candidates():
                    return True
            if alt_candidates:
                logging.info("Mobile candidate formats unconfirmed. Proceeding to candidate ID fallbacks...")
                if await try_alt_candidates():
                    return True

        logging.warning("All candidate login attempts failed or unconfirmed.")
        return False

    except Exception as e:
        logging.warning(f"Phase 1 Authentication Encountered Issue: {e}")
        return False


async def check_and_handle_in_crawl_login(page: Page, creds: dict, otp_callback=None) -> bool:
    """
    Opportunistic safety net: If a login modal unexpectedly pops up during context or financial execution
    (e.g., when clicking a game or wallet while unauthenticated), auto-submit credentials on the spot.
    """
    if not creds:
        return False
    try:
        modal_locators = page.locator('.loginModal, [class*="loginModal"], [class*="login-modal"]')
        if await modal_locators.count() > 0 and await modal_locators.first.is_visible():
            logging.info("Detected open login modal during crawl phases. Submitting credentials immediately...")
            return await phase_1_authentication(page, creds, otp_callback=otp_callback)
    except Exception as e:
        logging.debug(f"check_and_handle_in_crawl_login check passed: {e}")
    return False
