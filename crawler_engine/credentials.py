import os
import csv
import re
from urllib.parse import urlparse

def clean_url_to_homepage(url: str) -> str:
    """
    Extracts the clean root homepage URL (e.g. 'https://22match.com/')
    from any deep registration, affiliate funnel, or tracking link.
    """
    if not url:
        return url
    url_str = url.strip()
    if not url_str.startswith(("http://", "https://")):
        url_str = f"https://{url_str}"
    parsed = urlparse(url_str)
    scheme = parsed.scheme or "https"
    netloc = parsed.netloc
    if not netloc:
        return url
    return f"{scheme}://{netloc}/"


def normalize_url_for_login(url: str) -> str:
    """
    Auto-corrects registration and affiliate URLs to clean homepage URLs.
    When a target link points to a registration route (e.g. /registration?btag=... or #/register),
    cleaning it to the homepage root (e.g. https://domain.com/) ensures the crawler starts
    at the main portal with visible login triggers, avoiding trapped registration forms and modal overlays.
    """
    if not url:
        return url
    url_lower = url.lower()
    
    # Check if URL is a registration route, signup path, or affiliate landing funnel
    is_registration = any(k in url_lower for k in [
        "/registration", "/register", "#/register", "#/signup", "/signup", "/sign-up",
        "type=full_reg", "type=reg", "reg_type="
    ])
    
    if is_registration:
        return clean_url_to_homepage(url)
        
    return url


def get_seed_credentials(target_url: str, current_page_url: str = None, allow_jit: bool = True) -> dict:
    """
    Parses seed_accounts.csv and returns structured credentials.
    Uses strict priority scoring so exact domain matches always beat fuzzy name/stem matches.
    If no match is found, attempts an on-demand JIT sync against the configured Google Sheet.
    """
    csv_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "rules", "seed_accounts.csv")
    if not os.path.exists(csv_path):
        return None

    target_domain = urlparse(target_url).netloc.replace("www.", "").lower()
    page_domain = urlparse(current_page_url).netloc.replace("www.", "").lower() if current_page_url else ""

    def get_valid(val):
        return str(val).strip() if val and str(val).strip().upper() not in ["N/A", "NONE", ""] else None

    candidates = []

    with open(csv_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            db_url = row.get("Url", "")
            db_domain = urlparse(db_url).netloc.replace("www.", "").lower()
            name = (row.get("Name") or "").strip().lower()
            
            score = 0
            # Tier 1: Exact domain match (highest priority)
            if db_domain and (target_domain == db_domain or page_domain == db_domain):
                score = 100
            # Tier 2: Subdomain match
            elif db_domain and (target_domain.endswith("." + db_domain) or db_domain.endswith("." + target_domain)):
                score = 75
            # Tier 3: Domain containment match
            elif db_domain and (target_domain in db_domain or db_domain in target_domain):
                score = 50
            else:
                target_stem = target_domain.split('.')[0] if target_domain else ""
                db_stem = db_domain.split('.')[0] if db_domain else ""
                stem_match = bool(target_stem and db_stem and len(target_stem) >= 4 and target_stem == db_stem)
                name_match = bool(name and len(name) > 3 and (name == target_stem or name in target_domain or (page_domain and name in page_domain)))
                
                # Tier 4: Stem / name match
                if stem_match:
                    score = 30
                elif name_match:
                    score = 20

            if score > 0:
                otp_val = str(row.get("OTP (Y/N)", "")).strip().lower()
                captcha_val = str(row.get("Captcha (Y/N)", "")).strip().lower()
                
                otp_req = otp_val in ["yes", "y", "true"]
                captcha_req = captcha_val in ["yes", "y", "true"]

                mobile = get_valid(row.get("Mobile Number"))
                email = get_valid(row.get("E-mail ID"))
                username = get_valid(row.get("Username"))
                if username:
                    username = re.sub(r"\s*\(.*?\)", "", username).strip()
                password = row.get("Password", "")

                primary_id = mobile or username or email

                candidates.append((
                    score,
                    {
                        "name": row.get("Name", ""),
                        "username": primary_id,
                        "mobile": mobile,
                        "account_id": username,
                        "username_val": username,
                        "nickname": username,
                        "email": email,
                        "password": password,
                        "otp_required": otp_req,
                        "captcha_required": captcha_req,
                        "seed_url": db_url
                    }
                ))

    if candidates:
        # Sort by score descending and return the best match
        candidates.sort(key=lambda x: x[0], reverse=True)
        return candidates[0][1]

    # Just-In-Time (JIT) Dynamic Fallback: If not in local CSV, attempt on-demand Google Sheet sync
    if allow_jit and target_domain:
        try:
            from engine.sheet_sync import jit_sync_for_domain
            if jit_sync_for_domain(target_domain):
                return get_seed_credentials(target_url, current_page_url, allow_jit=False)
        except Exception as e:
            pass

    return None

