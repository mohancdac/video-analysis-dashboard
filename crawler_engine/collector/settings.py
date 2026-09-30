"""
Collector settings - read from the same environment the rest of the project uses
(api.py auto-loads .env into os.environ before any crawl starts).
"""
import os


def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


# Master switch. runner.py checks this same variable before importing the collector at all.
ENABLED = _flag("COLLECTOR_ENABLED", "0")

# Separate database for captured data. Empty = database "crawl_similarity_db" on the same
# server as the project's DATABASE_URL (auto-created). Set a full SQLAlchemy URL to override.
DATABASE_URL = os.environ.get("COLLECTOR_DATABASE_URL", "")

# Root folder; files land in {OUTPUT_ROOT}/{task_id}/collector/
OUTPUT_ROOT = os.environ.get("COLLECTOR_OUTPUT_ROOT", "outputs")

# Response bodies larger than this are recorded (URL + headers + size) but not stored.
MAX_BODY_BYTES = int(float(os.environ.get("COLLECTOR_MAX_BODY_MB", "10")) * 1024 * 1024)

# Upper bound on automatic HTML + screenshot snapshots per crawl (keeps the 60-90s budget).
MAX_SNAPSHOTS = int(os.environ.get("COLLECTOR_MAX_SNAPSHOTS", "15"))

# Free-text label for the network / VPN / exit used for this crawl (e.g. "office-vpn-mumbai").
NETWORK_LABEL = os.environ.get("COLLECTOR_NETWORK_LABEL", "")

# Exit-IP lookup (api.ipify.org via the browser) and ASN lookup (whois.cymru.com).
# These contact third-party services; set to 0 to disable.
EXTERNAL_LOOKUPS = _flag("COLLECTOR_EXTERNAL_LOOKUPS", "1")
