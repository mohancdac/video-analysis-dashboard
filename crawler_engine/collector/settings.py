"""
Collector settings - read from the environment (api.py auto-loads .env into os.environ
before any crawl starts). Nothing here is shared with the project's own config.
"""
import os


def _flag(name: str, default: str) -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


# Master switch. runner.py checks this same variable before importing the collector at all.
ENABLED = _flag("COLLECTOR_ENABLED", "0")

# Everything the collector keeps lives under this folder, outside the repo:
#   postgres/                  database files (docker-compose.yml in this folder)
#   blobs/ab/cd/<sha256>.ext   every unique captured file, stored once across all crawls
#   captures/<capture_uid>/    per-crawl snapshot links, for browsing by eye
#   backups/                   pg_dump backups (backup.sh)
DATA_DIR = os.path.abspath(os.path.expanduser(os.environ.get("SIMILARITY_DATA_DIR", "~/similarity-data")))

# The collector's own database (docker-compose.yml in this folder), never the project's DB.
DATABASE_URL = os.environ.get(
    "COLLECTOR_DATABASE_URL",
    "postgresql://similarity:similarity@localhost:5434/similarity",
)

# Response bodies larger than this are recorded (URL + headers + size) but not stored.
MAX_BODY_BYTES = int(float(os.environ.get("COLLECTOR_MAX_BODY_MB", "10")) * 1024 * 1024)

# Images (logos, banners, icons) are stored only up to this size.
MAX_IMAGE_BYTES = int(float(os.environ.get("COLLECTOR_MAX_IMAGE_MB", "0.3")) * 1024 * 1024)

# API polling: at most this many DIFFERENT bodies are stored per endpoint (method+host+path)
# per crawl; later ones keep their row and hash but not the bytes.
MAX_BODIES_PER_ENDPOINT = int(os.environ.get("COLLECTOR_MAX_BODIES_PER_ENDPOINT", "3"))

# Page changes without navigation (drawers, modals): checked every DOM_POLL_S seconds per tab,
# HTML saved at most once per DOM_MIN_GAP_S per tab and MAX_DOM_CAPTURES per crawl.
DOM_POLL_S = float(os.environ.get("COLLECTOR_DOM_POLL_S", "2"))
DOM_MIN_GAP_S = float(os.environ.get("COLLECTOR_DOM_MIN_GAP_S", "5"))
MAX_DOM_CAPTURES = int(os.environ.get("COLLECTOR_MAX_DOM_CAPTURES", "20"))

# Upper bound on automatic HTML + screenshot snapshots per crawl (keeps the 60-90s budget).
MAX_SNAPSHOTS = int(os.environ.get("COLLECTOR_MAX_SNAPSHOTS", "15"))

# Distinct hosts (target, mirrors, gateways) that get TLS / IP / DNS / site-file capture.
MAX_HOSTS = int(os.environ.get("COLLECTOR_MAX_HOSTS", "10"))

# Seconds to wait for a response body before giving up (streaming responses never finish).
BODY_TIMEOUT_S = float(os.environ.get("COLLECTOR_BODY_TIMEOUT_S", "10"))

# Seconds after landing on a home page before its "home_clean" snapshot (popups dismissed).
HOME_CLEAN_DELAY_S = float(os.environ.get("COLLECTOR_HOME_CLEAN_DELAY_S", "8"))

# Pending rows are written to the DB at least this often, so a crashed crawl keeps its data.
FLUSH_INTERVAL_S = float(os.environ.get("COLLECTOR_FLUSH_INTERVAL_S", "5"))

# Enrichment job (enrich.py): a domain's RDAP / crt.sh lookup is repeated once it is older than this.
ENRICH_MAX_AGE_DAYS = float(os.environ.get("COLLECTOR_ENRICH_MAX_AGE_DAYS", "30"))

# Free-text label for the network / VPN / exit used for this crawl (e.g. "office-vpn-mumbai").
NETWORK_LABEL = os.environ.get("COLLECTOR_NETWORK_LABEL", "")

# Exit-IP lookup (api.ipify.org) and DNS/ASN lookups over DNS-over-HTTPS (cloudflare-dns.com),
# both sent through the crawl's browser session. Set to 0 to disable these third-party calls.
EXTERNAL_LOOKUPS = _flag("COLLECTOR_EXTERNAL_LOOKUPS", "1")
