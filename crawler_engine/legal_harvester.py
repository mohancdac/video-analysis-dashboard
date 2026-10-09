import re
import logging
from urllib.parse import urlparse, urljoin
from playwright.async_api import Page

async def perform_smooth_footer_journey(page: Page):
    """
    Phase 3a: Progressive smooth scrolling from header down to footer.
    Ensures complete visual capture of the entire platform for court-ready video recording,
    while triggering lazy-loaded components and footer navigation.
    """
    logging.info("Executing smooth video footer journey...")
    try:
        await page.evaluate("window.scrollBy({ top: window.innerHeight * 0.8, behavior: 'smooth' })")
        await page.wait_for_timeout(800)

        await page.evaluate("window.scrollBy({ top: window.innerHeight * 1.2, behavior: 'smooth' })")
        await page.wait_for_timeout(800)

        await page.evaluate("window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' })")
        await page.wait_for_timeout(1500)

        await page.evaluate("window.scrollBy({ top: -150, behavior: 'smooth' })")
        await page.wait_for_timeout(500)
    except Exception as e:
        logging.debug(f"Smooth footer journey error: {e}")


async def harvest_footer_legal_intelligence(page: Page, base_url: str, domain: str, forensic_store: dict):
    """
    Phase 3b: Extracts corporate entity, licensing disclaimers, T&C, and support channels
    from footer links and footer text.
    """
    logging.info("Phase 3: Harvesting Footer Legal & Corporate Intelligence...")
    if forensic_store is None:
        return
    legal_data = {
        "company_name": None,
        "registration_number": None,
        "registered_address": None,
        "license_number": None,
        "jurisdiction": None,
        "official_emails": [],
        "official_telegrams": [],
        "official_whatsapps": [],
        "footer_links": [],
        "disclaimer_text": ""
    }

    try:
        footer_info = await page.evaluate(r"""() => {
            const footers = Array.from(document.querySelectorAll('footer, .footer, #footer, [class*="footer"], .bottom-info'));
            let allText = '';
            const links = [];

            for (const f of footers) {
                allText += ' ' + (f.innerText || '');
                const anchors = f.querySelectorAll('a[href]');
                for (const a of anchors) {
                    const text = (a.innerText || a.textContent || '').trim();
                    const href = a.getAttribute('href') || '';
                    if (text && href) {
                        links.push({ text: text, href: href });
                    }
                }
            }

            const targetPatterns = /(about\s*us|company|terms|rules|privacy|license|contact|support|help|whatsapp|telegram)/i;
            const globalAnchors = document.querySelectorAll('a[href]');
            for (const a of globalAnchors) {
                const text = (a.innerText || a.textContent || '').trim();
                const href = a.getAttribute('href') || '';
                const isTarget = targetPatterns.test(text) || 
                                 /wa\.me|whatsapp|t\.me|telegram|mailto:/i.test(href) ||
                                 /\/static\/(about|privacy|terms)/i.test(href);
                if (isTarget && href && !links.some(l => l.href === href)) {
                    links.push({ text: text || 'Support/Legal', href: href });
                }
            }

            return { text: allText.trim(), links: links };
        }""")

        onpage_text = footer_info.get("text", "")
        raw_links = footer_info.get("links", [])
        # Filter out WAF / Cloudflare challenge links & text
        waf_keywords = ["cloudflare", "challenges.cloudflare", "recaptcha", "hcaptcha", "utm_source=challenge"]
        clean_links = [
            l for l in raw_links
            if not any(b in l.get("href", "").lower() or b in l.get("text", "").lower() for b in waf_keywords)
        ]
        legal_data["footer_links"] = clean_links[:15]

        # Ignore onpage_text if it is purely a Cloudflare/WAF challenge page
        is_waf_page = "performance and security by cloudflare" in onpage_text.lower() or "ray id:" in onpage_text.lower()
        if is_waf_page:
            onpage_text = re.sub(r"Ray ID:[^\n]+|Performance and Security by Cloudflare|Privacy", "", onpage_text, flags=re.IGNORECASE).strip()

        lic_match = re.search(r"\b((?:[0-9]{3,5}/[A-Z]{2,5}|GLH-[A-Z0-9\-]+|[A-Z0-9]{4,10}/[A-Z0-9]{3,6}|OGL/[0-9]{4}/[0-9]{3,4}/[0-9]{3,4}))\b", onpage_text)
        if lic_match:
            legal_data["license_number"] = lic_match.group(1)

        reg_match = re.search(r"(?:registration|reg|company)\s*(?:no\.?|number|#)\s*[:\-]?\s*([0-9A-Za-z\-_]{4,20})", onpage_text, re.IGNORECASE)
        if reg_match:
            legal_data["registration_number"] = reg_match.group(1).strip()

        addr_match = re.search(r"(?:registered\s*(?:office|address)|registered\s*at|address\s*at)\s*(?:is|at|:)?\s*([A-Za-z0-9\s,\.\-]{10,90}(?:Curaçao|Curacao|Malta|Cyprus|London|UK|Isle of Man|Gibraltar|Belize|Seychelles|Kahnawake|Philippines|Costa Rica))", onpage_text, re.IGNORECASE)
        if addr_match:
            legal_data["registered_address"] = addr_match.group(1).strip()

        for jur in ["Curacao", "Curaçao", "Malta", "Isle of Man", "PAGCOR", "Kahnawake", "United Kingdom", "Cyprus", "Gibraltar"]:
            if jur.lower() in onpage_text.lower():
                legal_data["jurisdiction"] = jur
                break

        corp_match = re.search(r"(?:operated\s*by|owned\s*by|licensed\s*to)\s*([A-Za-z0-9\s,\.]{3,50}(?:N\.V\.|Ltd|Limited|Corporation|B\.V\.))", onpage_text, re.IGNORECASE)
        if corp_match:
            legal_data["company_name"] = corp_match.group(1).strip()

        emails = set(re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b", onpage_text))
        legal_data["official_emails"] = [e for e in emails if "cloudflare" not in e.lower()]

        for l in clean_links:
            href = l.get("href", "").strip()
            href_lower = href.lower()
            if href_lower.startswith("mailto:"):
                clean_email = href.split(":", 1)[1].split("?")[0].strip()
                if clean_email and clean_email not in legal_data["official_emails"] and "cloudflare" not in clean_email.lower():
                    legal_data["official_emails"].append(clean_email)
            elif "t.me/" in href_lower or "telegram.me/" in href_lower:
                if href not in legal_data["official_telegrams"]:
                    legal_data["official_telegrams"].append(href)
            elif "wa.me/" in href_lower or "whatsapp.com/" in href_lower:
                m_wa = re.search(r"(?:wa\.me/|phone=)(\+?[0-9]{8,15})", href)
                if m_wa:
                    formatted_wa = f"+{m_wa.group(1).lstrip('+')}"
                    if formatted_wa not in legal_data["official_whatsapps"]:
                        legal_data["official_whatsapps"].append(formatted_wa)
                elif href not in legal_data["official_whatsapps"]:
                    legal_data["official_whatsapps"].append(href)

        target_subpages = [l for l in clean_links if any(k in l.get("text", "").lower() for k in ["about", "terms", "license", "company", "rules", "policy"])]

        for sp in target_subpages[:3]:
            bg_page = None
            try:
                sub_url = urljoin(base_url, sp["href"])
                logging.info(f"[BACKGROUND TAB] Silently inspecting legal subpage: {sub_url} ({sp.get('text')})")

                bg_page = await page.context.new_page()
                await bg_page.goto(sub_url, timeout=10000, wait_until="domcontentloaded")
                await bg_page.wait_for_timeout(1500)
                sub_text = await bg_page.evaluate("() => (document.body.innerText || '').substring(0, 15000)")

                if not legal_data["company_name"]:
                    corp_match = re.search(r"(?:operated\s*by|owned\s*by|licensed\s*to)\s*([A-Za-z0-9\s,\.]{3,50}(?:N\.V\.|Ltd|Limited|Corporation|B\.V\.))", sub_text, re.IGNORECASE)
                    if corp_match:
                        legal_data["company_name"] = corp_match.group(1).strip()
                if not legal_data["registration_number"]:
                    reg_match = re.search(r"(?:registration|reg|company)\s*(?:no\.?|number|#)\s*[:\-]?\s*([0-9A-Za-z\-_]{4,20})", sub_text, re.IGNORECASE)
                    if reg_match:
                        legal_data["registration_number"] = reg_match.group(1).strip()
                if not legal_data["registered_address"]:
                    addr_match = re.search(r"(?:registered\s*(?:office|address)|registered\s*at|address\s*at)\s*(?:is|at|:)?\s*([A-Za-z0-9\s,\.\-]{10,90}(?:Curaçao|Curacao|Malta|Cyprus|London|UK|Isle of Man|Gibraltar|Belize|Seychelles|Kahnawake|Philippines|Costa Rica))", sub_text, re.IGNORECASE)
                    if addr_match:
                        legal_data["registered_address"] = addr_match.group(1).strip()
                if not legal_data["license_number"]:
                    lic_match = re.search(r"\b((?:[0-9]{3,5}/[A-Z]{2,5}|GLH-[A-Z0-9\-]+|[A-Z0-9]{4,10}/[A-Z0-9]{3,6}|OGL/[0-9]{4}/[0-9]{3,4}/[0-9]{3,4}))\b", sub_text)
                    if lic_match:
                        legal_data["license_number"] = lic_match.group(1)
                if not legal_data["jurisdiction"]:
                    for jur in ["Curacao", "Curaçao", "Malta", "Isle of Man", "PAGCOR", "Kahnawake", "United Kingdom", "Cyprus", "Gibraltar"]:
                        if jur.lower() in sub_text.lower():
                            legal_data["jurisdiction"] = jur
                            break
                sub_emails = set(re.findall(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,7}\b", sub_text))
                for em in sub_emails:
                    if em not in legal_data["official_emails"] and "cloudflare" not in em.lower():
                        legal_data["official_emails"].append(em)
                if not legal_data.get("disclaimer_text"):
                    disc_match = re.search(r"(disclaimer|responsible\s*gaming|18\+|gambling\s*is|not\s*a\s*licensed)[^\n]{0,300}", sub_text, re.IGNORECASE)
                    if disc_match:
                        legal_data["disclaimer_text"] = disc_match.group(0)[:500]
            except Exception as ex:
                logging.debug(f"[BACKGROUND TAB] Legal subpage inspection error: {ex}")
            finally:
                if bg_page:
                    try:
                        await bg_page.close()
                    except Exception:
                        pass

        if not legal_data.get("disclaimer_text") and not is_waf_page:
            legal_data["disclaimer_text"] = onpage_text[:1000]
        forensic_store["legal_intelligence"] = legal_data
        logging.info(f"✔ Legal Intelligence Harvested: Company: '{legal_data['company_name']}', Reg: '{legal_data['registration_number']}', License: '{legal_data['license_number']}', Emails: {legal_data['official_emails']}")
    except Exception as e:
        logging.warning(f"harvest_footer_legal_intelligence error: {e}")
