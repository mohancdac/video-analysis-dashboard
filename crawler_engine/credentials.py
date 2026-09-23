import os
import csv
import re
from urllib.parse import urlparse

def normalize_url_for_login(url: str) -> str:
    """
    Auto-corrects registration URLs to login URLs.
    Many seed entries contain #/register?invitationCode=... which lands on a registration
    form rather than a login form.
    """
    if not url:
        return url
    if "#/register" in url:
        return re.sub(r"#/register(\?[^#]*)?", "#/login", url)
    elif "/register" in url and "#" not in url:
        return re.sub(r"/register(\?[^#]*)?", "/login", url)
    return url


def get_seed_credentials(target_url: str, current_page_url: str = None) -> dict:
    """
    Parses seed_accounts.csv and returns structured credentials.
    Performs fuzzy matching across exact domain, subdomains, redirect URLs, and platform names.
    """
    csv_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "rules", "seed_accounts.csv")
    if not os.path.exists(csv_path):
        return None

    target_domain = urlparse(target_url).netloc.replace("www.", "").lower()
    page_domain = urlparse(current_page_url).netloc.replace("www.", "").lower() if current_page_url else ""

    def get_valid(val):
        return str(val).strip() if val and str(val).strip().upper() not in ["N/A", "NONE", ""] else None

    with open(csv_path, mode="r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            db_url = row.get("Url", "")
            db_domain = urlparse(db_url).netloc.replace("www.", "").lower()
            name = (row.get("Name") or "").strip().lower()
            domain_match = bool(
                db_domain and (
                    target_domain == db_domain
                    or target_domain in db_domain
                    or db_domain in target_domain
                    or (page_domain and (page_domain == db_domain or page_domain in db_domain or db_domain in page_domain))
                )
            )

            name_match = bool(
                name
                and len(name) > 3
                and (name in target_domain or (page_domain and name in page_domain))
            )

            target_stem = target_domain.split('.')[0] if target_domain else ""
            db_stem = db_domain.split('.')[0] if db_domain else ""
            stem_match = bool(target_stem and db_stem and len(target_stem) >= 4 and (target_stem == db_stem or target_stem in db_stem or db_stem in target_stem))

            if domain_match or name_match or stem_match:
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

                return {
                    "name": row.get("Name", ""),
                    "username": primary_id,
                    "mobile": mobile,
                    "account_id": username,
                    "email": email,
                    "password": password,
                    "otp_required": otp_req,
                    "captcha_required": captcha_req,
                    "seed_url": db_url
                }

    return None
