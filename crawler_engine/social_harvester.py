import re
import logging
from urllib.parse import urlparse, parse_qs, unquote
from playwright.async_api import Page

# Normalized regex patterns for social and support identification
TELEGRAM_PATTERN = re.compile(r"(?:https?://)?(?:t\.me|telegram\.me|telegram\.dog)/([a-zA-Z0-9_+]+)", re.IGNORECASE)
WHATSAPP_LINK_PATTERN = re.compile(r"(?:https?://)?(?:wa\.me|api\.whatsapp\.com/send\?phone=|chat\.whatsapp\.com/)([a-zA-Z0-9_+]+)", re.IGNORECASE)
WHATSAPP_RAW_PHONE = re.compile(r"(?:\+?91[\s\-]?)?[6-9]\d{9}")
YOUTUBE_PATTERN = re.compile(r"(?:https?://)?(?:www\.)?(?:youtube\.com/(?:c/|channel/|user/|@)?([a-zA-Z0-9_\-\.]+)|youtu\.be/([a-zA-Z0-9_\-]+))", re.IGNORECASE)
INSTAGRAM_PATTERN = re.compile(r"(?:https?://)?(?:www\.)?instagram\.com/([a-zA-Z0-9_\.]+)", re.IGNORECASE)
FACEBOOK_PATTERN = re.compile(r"(?:https?://)?(?:www\.)?(?:facebook\.com|fb\.me|fb\.com)/([a-zA-Z0-9_\.\-]+)", re.IGNORECASE)
TWITTER_PATTERN = re.compile(r"(?:https?://)?(?:www\.)?(?:twitter\.com|x\.com)/([a-zA-Z0-9_]+)", re.IGNORECASE)
EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")

# Exclusion list for false positives (WAFs, generic libraries, social share endpoints)
EXCLUDED_USERNAMES = {
    "share", "intent", "sharer", "home", "about", "privacy", "terms", "login", 
    "signup", "register", "contact", "help", "support", "null", "undefined",
    "cloudflare", "recaptcha", "google", "facebook", "twitter", "instagram", "youtube"
}


def clean_phone_number(raw: str) -> str:
    """Normalize phone numbers to international standard format."""
    digits = re.sub(r"[^\d+]", "", raw)
    if digits.startswith("+"):
        return digits
    if len(digits) == 10 and digits[0] in "6789":
        return f"+91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return f"+{digits}"
    return f"+{digits}" if digits else ""


async def harvest_social_channels(page: Page, stage: str = "pre_login") -> dict:
    """
    Harvests Telegram, WhatsApp, YouTube, Instagram, Facebook, X, and Customer Support channels
    from the current DOM state (links, buttons, iframes, script variables, drawer menus).
    """
    logging.info(f"Phase Social [{stage.upper()}]: Scanning DOM for social platforms and support channels...")
    results = {
        "telegrams": [],
        "whatsapps": [],
        "youtubes": [],
        "instagrams": [],
        "facebooks": [],
        "twitters": [],
        "support_emails": [],
        "live_chat_widgets": [],
        "raw_support_links": []
    }

    try:
        dom_data = await page.evaluate(r"""() => {
            const items = [];
            
            // 1. Gather all anchor links
            const anchors = document.querySelectorAll('a[href]');
            for (const a of anchors) {
                const href = a.getAttribute('href') || '';
                const text = (a.innerText || a.textContent || '').trim();
                const title = a.getAttribute('title') || '';
                const aria = a.getAttribute('aria-label') || '';
                if (href && !href.startsWith('javascript:void') && !href.startsWith('#')) {
                    items.push({ href: href, text: `${text} ${title} ${aria}`.trim() });
                }
            }

            // 2. Gather clickable elements with onclick / data-url
            const clickables = document.querySelectorAll('[onclick], [data-url], [data-href], [data-link]');
            for (const el of clickables) {
                const oc = el.getAttribute('onclick') || '';
                const dUrl = el.getAttribute('data-url') || el.getAttribute('data-href') || el.getAttribute('data-link') || '';
                const text = (el.innerText || el.textContent || '').trim();
                
                // Extract URL from window.open('...') or location.href = '...'
                const match = oc.match(/(?:window\.open|location\.href\s*=)\s*['"]([^'"]+)['"]/);
                if (match && match[1]) {
                    items.push({ href: match[1], text: text });
                } else if (dUrl) {
                    items.push({ href: dUrl, text: text });
                }
            }

            // 3. Gather iframes (LiveChat, Tawk.to, Zendesk, Crisp)
            const iframes = document.querySelectorAll('iframe[src]');
            for (const ifr of iframes) {
                const src = ifr.getAttribute('src') || '';
                if (/tawk\.to|crisp\.chat|livechatinc|zendesk|intercom|jivo/i.test(src)) {
                    items.push({ href: src, text: 'LiveChat Widget' });
                }
            }

            // 4. Gather text from floating support containers
            const supportContainers = document.querySelectorAll('[class*="support"], [class*="help"], [class*="contact"], [class*="service"], [id*="support"], [id*="contact"]');
            let supportText = '';
            for (const c of supportContainers) {
                supportText += ' ' + (c.innerText || '');
            }

            return {
                items: items,
                supportText: supportText.trim()
            };
        }""")

        items = dom_data.get("items", [])
        support_text = dom_data.get("supportText", "")

        seen_links = set()

        for item in items:
            href = item.get("href", "").strip()
            text = item.get("text", "").strip()

            if not href or href in seen_links:
                continue
            seen_links.add(href)

            lower_href = href.lower()

            # --- 1. TELEGRAM ---
            tg_match = TELEGRAM_PATTERN.search(href)
            if tg_match:
                username = tg_match.group(1).rstrip("/")
                if username.lower() not in EXCLUDED_USERNAMES and len(username) >= 3:
                    full_url = f"https://t.me/{username}"
                    if full_url not in results["telegrams"]:
                        results["telegrams"].append(full_url)
                        logging.info(f"[{stage.upper()}] Found Telegram Channel: {full_url}")

            # --- 2. WHATSAPP ---
            wa_match = WHATSAPP_LINK_PATTERN.search(href)
            if wa_match:
                wa_val = wa_match.group(1).rstrip("/")
                if "chat.whatsapp.com" in lower_href:
                    invite_link = f"https://chat.whatsapp.com/{wa_val}"
                    if invite_link not in results["whatsapps"]:
                        results["whatsapps"].append(invite_link)
                        logging.info(f"[{stage.upper()}] Found WhatsApp Group: {invite_link}")
                else:
                    phone = clean_phone_number(wa_val)
                    if phone and phone not in results["whatsapps"]:
                        results["whatsapps"].append(phone)
                        logging.info(f"[{stage.upper()}] Found WhatsApp Contact: {phone}")

            # Also check for tel: or whatsapp:// scheme
            if lower_href.startswith("whatsapp://") or "send?phone=" in lower_href:
                parsed = urlparse(href)
                params = parse_qs(parsed.query)
                phone_param = params.get("phone", [""])[0]
                if phone_param:
                    phone = clean_phone_number(phone_param)
                    if phone and phone not in results["whatsapps"]:
                        results["whatsapps"].append(phone)

            # --- 3. YOUTUBE ---
            yt_match = YOUTUBE_PATTERN.search(href)
            if yt_match:
                handle = yt_match.group(1) or yt_match.group(2)
                if handle and handle.lower() not in EXCLUDED_USERNAMES:
                    clean_yt = f"https://youtube.com/{handle}" if not href.startswith("http") else href
                    clean_yt = clean_yt.split("?")[0]
                    if clean_yt not in results["youtubes"]:
                        results["youtubes"].append(clean_yt)
                        logging.info(f"[{stage.upper()}] Found YouTube Channel: {clean_yt}")

            # --- 4. INSTAGRAM ---
            insta_match = INSTAGRAM_PATTERN.search(href)
            if insta_match:
                handle = insta_match.group(1).rstrip("/")
                if handle.lower() not in EXCLUDED_USERNAMES and not handle.startswith("p/"):
                    clean_insta = f"https://instagram.com/{handle}"
                    if clean_insta not in results["instagrams"]:
                        results["instagrams"].append(clean_insta)
                        logging.info(f"[{stage.upper()}] Found Instagram Account: {clean_insta}")

            # --- 5. FACEBOOK ---
            fb_match = FACEBOOK_PATTERN.search(href)
            if fb_match:
                handle = fb_match.group(1).rstrip("/")
                if handle.lower() not in EXCLUDED_USERNAMES and not handle.startswith("dialog/"):
                    clean_fb = f"https://facebook.com/{handle}"
                    if clean_fb not in results["facebooks"]:
                        results["facebooks"].append(clean_fb)
                        logging.info(f"[{stage.upper()}] Found Facebook Page: {clean_fb}")

            # --- 6. TWITTER / X ---
            tw_match = TWITTER_PATTERN.search(href)
            if tw_match:
                handle = tw_match.group(1).rstrip("/")
                if handle.lower() not in EXCLUDED_USERNAMES:
                    clean_tw = f"https://x.com/{handle}"
                    if clean_tw not in results["twitters"]:
                        results["twitters"].append(clean_tw)
                        logging.info(f"[{stage.upper()}] Found X/Twitter Handle: {clean_tw}")

            # --- 7. EMAIL ---
            if lower_href.startswith("mailto:"):
                email = lower_href.replace("mailto:", "").split("?")[0].strip()
                if email and email not in results["support_emails"]:
                    results["support_emails"].append(email)

            # --- 8. LIVE CHAT WIDGETS ---
            for widget_domain in ["tawk.to", "crisp.chat", "livechatinc.com", "zendesk.com", "intercom.io", "jivosite.com"]:
                if widget_domain in lower_href:
                    if href not in results["live_chat_widgets"]:
                        results["live_chat_widgets"].append(href)
                        logging.info(f"[{stage.upper()}] Found LiveChat Widget: {href}")

        # Text regex pass on support container text
        if support_text:
            text_emails = EMAIL_PATTERN.findall(support_text)
            for em in text_emails:
                em_clean = em.strip().lower()
                if em_clean not in results["support_emails"] and not em_clean.endswith(".png") and not em_clean.endswith(".jpg"):
                    results["support_emails"].append(em_clean)

            text_tgs = TELEGRAM_PATTERN.findall(support_text)
            for tg in text_tgs:
                if tg.lower() not in EXCLUDED_USERNAMES:
                    tg_url = f"https://t.me/{tg}"
                    if tg_url not in results["telegrams"]:
                        results["telegrams"].append(tg_url)

    except Exception as e:
        logging.warning(f"Error during social harvesting [{stage}]: {e}")

    return results


def merge_social_intelligence(existing: dict, new_data: dict) -> dict:
    """
    Safely unions and deduplicates social intelligence records from multiple crawl stages.
    """
    if not existing:
        existing = {
            "telegrams": [],
            "whatsapps": [],
            "youtubes": [],
            "instagrams": [],
            "facebooks": [],
            "twitters": [],
            "support_emails": [],
            "live_chat_widgets": [],
            "raw_support_links": []
        }

    for key in existing:
        existing_list = existing.get(key, [])
        new_list = new_data.get(key, [])
        combined = list(dict.fromkeys(existing_list + new_list))
        existing[key] = combined

    return existing
