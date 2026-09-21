"""
Config for the Telegram network crawler.

Get api_id / api_hash from https://my.telegram.org -> API Development Tools.
DO NOT commit this file with real credentials to a public repo.
"""

import os
from dotenv import load_dotenv

load_dotenv()

# --- Telegram API credentials ---
API_ID = int(os.getenv("TELEGRAM_API_ID", "0"))
API_HASH = os.getenv("TELEGRAM_API_HASH", "")
PHONE = os.getenv("TELEGRAM_PHONE", "")
SESSION_NAME = os.getenv("TELEGRAM_SESSION_NAME", "crawler_session")

# --- Crawl settings ---
MESSAGES_PER_CHANNEL = 300     # how many recent messages to pull per channel per pass
# Ceiling for an analyst-requested deeper re-fetch (Investigation page). Each message is one
# more row plus its extraction work, and a long pull holds one account on one channel for the
# whole time — so a hand-typed depth is clamped to this rather than trusted.
MAX_MESSAGES_PER_REQUEST = 3000
MAX_CHANNELS_PER_RUN = 200     # safety cap so a run doesn't spiral
REQUEST_DELAY_SECONDS = 2.5    # legacy base delay (kept for back-compat; superseded by MIN/MAX below)
REQUEST_DELAY_MIN = 1.5        # per-API-call wait is randomised uniformly in [MIN, MAX] seconds
REQUEST_DELAY_MAX = 4.5        # randomising the gap makes the request cadence look less robotic
RETRY_DELAY_SECONDS = 60       # retry ordinary transient failures after this delay
MAX_QUEUE_ATTEMPTS = 5         # flood waits use Telegram's supplied delay; other failures retry this many times
MAX_FLOOD_SLEEP_SECONDS = 180  # if a flood wait exceeds this, stop the pass instead of blocking; resume via next Start
RESOLVES_PER_HOUR = 10         # self-imposed cap on username resolutions/account/hour (the flood-prone op).
                               # When spent, the worker keeps doing cheap FETCH_HISTORY + analysis instead.
INVITE_CHECKS_PER_HOUR = 5     # stricter sub-cap on CheckChatInvite calls/account/hour. Invite checks are
                               # the most ban-prone resolve (they produced every multi-hour flood in the logs),
                               # so they get their own budget inside the overall RESOLVES_PER_HOUR ceiling.
FETCH_ADMINS = True            # capture channel owner/admins after a history fetch (+1 API call/channel).
                               # Auto-skipped for public broadcast channels, which almost always restrict the
                               # admin list; set False to drop the call entirely.
FETCH_FULL_CHANNEL = True      # GetFullChannel after a history fetch (+1 API call/channel, once per channel).
                               # The ONLY source of subscriber count and the channel bio — neither is on the
                               # Channel object that resolve returns. Skipped once both are known, so re-crawls
                               # pay nothing; set False to drop member counts and bios entirely.

# --- Niche filtering: a local model reads the channel name --------------------------------
# The single switch. True: a discovered channel is queued only if the name gate says it is in
# scope. False: everything discovered is queued, which is for small test crawls only.
#
# `NICHE_KEYWORDS` used to live here -- ~70 lines of gambling vocabulary in nine scripts,
# substring-matched against the title. It was exact and blind: measured 2026-09-02 over the
# corpus, **76% of confirmed High Risk (Gambling) channels were invisible to it by name**,
# because India-facing betting advertises in words it did not carry -- "book" (a bookmaker),
# "id" (an account sold by an agent), "exch", "session", "toss", "line", "anna". It is gone,
# and `docs/channel-name-gate.prompt.txt` carries that vocabulary and a great deal more.
#
# **There is no second opinion any more.** When the model cannot answer, the channel is
# skipped -- see `frontier.decide_niche`, which is where that decision is written down and
# argued. `NAME_GATE_UNDECIDED_LIMIT` below is what stops that being silent.
ENFORCE_NICHE_FILTER = True

# LM Studio's OpenAI-compatible server. Local by default: this is an investigative corpus and
# channel names must not leave the machine.
# Re-check the sites a channel promotes as the report is built, so the document carries
# today's answer rather than whatever was last stored.
#
# **This is an outbound request to a site under investigation, made without an analyst
# present.** The operator sees this machine's address in their logs, once per host per
# report, and the complaint dispatcher issues reports unattended -- so turning this on is a
# deliberate decision about exposure, taken by the owner on 2026-09-21, and not a default
# that drifted in. Set PROBE_BEFORE_REPORT=0 to go back to probing only what an analyst with
# WEBSITE_PROBE asked for.
PROBE_BEFORE_REPORT = os.getenv("PROBE_BEFORE_REPORT", "1") not in ("0", "false", "False", "")

NAME_GATE_URL = os.getenv("NAME_GATE_URL", "http://127.0.0.1:1234")
NAME_GATE_MODEL = os.getenv("NAME_GATE_MODEL", "google/gemma-4-e4b")

# Generous, because the FIRST call pays for the prompt: ~24s cold against ~2-3s once LM Studio
# has cached the prefix. A tight timeout would fail every worker's first question and then
# succeed for the rest, which reads as an intermittent fault rather than a warm-up.
NAME_GATE_TIMEOUT = float(os.getenv("NAME_GATE_TIMEOUT", "45"))

# Attempts per name before giving up. With no keyword list behind it, a transient failure is
# now a channel skipped rather than a channel handled by the old rule, so it is worth a couple
# of retries: LM Studio is local, and the usual cause is a model still loading or a request
# arriving while another is mid-generation.
NAME_GATE_ATTEMPTS = int(os.getenv("NAME_GATE_ATTEMPTS", "3"))
NAME_GATE_RETRY_DELAY = float(os.getenv("NAME_GATE_RETRY_DELAY", "2"))

# How many unanswered names a worker tolerates before it stops rather than carrying on
# skipping everything it meets. A crawl that quietly stops expanding is the failure this whole
# gate is most likely to cause and the hardest to notice: nothing errors, no task fails, the
# queue simply stops growing. Set to 0 to disable the brake.
NAME_GATE_UNDECIDED_LIMIT = int(os.getenv("NAME_GATE_UNDECIDED_LIMIT", "20"))

# The prompt is versioned in this repository and sent on every call. An LM Studio preset would
# work too and is deliberately not the default: it is invisible state, and somebody editing it
# in the GUI would change what the crawl treats as in scope with nothing recording that it
# happened. Set NAME_GATE_SEND_PROMPT=0 to use the server's preset instead.
NAME_GATE_PROMPT_FILE = os.getenv(
    "NAME_GATE_PROMPT_FILE",
    os.path.join(os.path.dirname(os.path.abspath(__file__)),
                 "docs", "channel-name-gate.prompt.txt"))
NAME_GATE_SEND_PROMPT = os.getenv("NAME_GATE_SEND_PROMPT", "1") not in ("0", "false", "False", "")

# How long one attachment transfer may take before it is abandoned.
#
# Telethon retries a stalled download internally and has no deadline of its own, so a file
# server that accepts the connection and then goes quiet blocks the worker for ever. That is
# not hypothetical: it wedged three workers for up to ten and a half hours each, and it is
# close to invisible -- the process stays alive, `get_worker_status` keeps saying
# `running: True`, the task stays CLAIMED so its channel cannot be re-queued, and the only
# symptom anywhere is that `progress.done` stops advancing.
#
# Generous rather than tight: the ceiling is 100MB for an APK and a slow link legitimately
# needs minutes. This bounds a transfer that has stopped moving, not a slow one.
MEDIA_DOWNLOAD_TIMEOUT = float(os.getenv("MEDIA_DOWNLOAD_TIMEOUT", "180"))

# --- Discovery frontier gate ---
# Only expand the crawl (promote a discovered reference to a resolve task) when at least
# one channel that referenced it is itself on-niche — i.e. classified with a gambling
# risk_score >= this threshold — or the reference is a seed. References seen ONLY from
# off-niche channels (crypto/low-risk) stay recorded as observations but are NOT crawled,
# so the frontier stops drifting into the crypto/general graph those channels cross-promote.
# 30 = expand from High + Medium risk; 60 = expand from High risk only (strict gambling).
EXPAND_MIN_RISK = 30

# --- Media / OCR ---
# Images must be downloaded DURING the crawl: Telegram file references expire, so nothing
# stored for later can fetch them. Off by default so an existing crawl does not start
# consuming disk without someone deciding to.
DOWNLOAD_MEDIA = os.getenv("DOWNLOAD_MEDIA", "1") not in ("0", "false", "False", "")

# Where blobs live. Content-addressed, so this directory can be moved to a NAS wholesale —
# nothing records a path, only the content hash.
MEDIA_ROOT = os.getenv("MEDIA_ROOT", os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                  "media"))

# Video is one to two orders of magnitude larger than a promo creative and nothing downstream
# can read it — OCR over frames is a separate job. Turning this on is a config change rather
# than a code change, but expect the disk cost to change character entirely.
DOWNLOAD_VIDEO = os.getenv("DOWNLOAD_VIDEO", "0") not in ("0", "false", "False", "")

# Android packages the channels hand out. Off by default, and the default matters more here
# than for video: these are live malware samples from the operators under investigation, and
# pulling them onto a CDAC machine is a decision someone should make on purpose rather than
# inherit. They are stored, hashed and indexed so an analyst can ask which channels pushed a
# given APK; nothing unpacks, installs or executes them.
DOWNLOAD_APK = os.getenv("DOWNLOAD_APK", "0") not in ("0", "false", "False", "")

# How often a worker refreshes the `intel` index from the collection tables. The index is a
# projection, so anything crawled since the last run is invisible to Reverse Lookup until it
# is rebuilt -- and nothing rebuilt it, so the index sat three days stale with a quarter to a
# half of every kind missing. A worker does it because a worker is what changes the data.
# 0 disables it, for an operator who would rather run scripts/refresh_intel.py from cron.
INTEL_REFRESH_SECONDS = int(os.getenv("INTEL_REFRESH_SECONDS", "900"))

# --- Pushing complaint results back to the complaint-tracking tool ---
# Their callback, which scripts/dispatch_complaint_results.py posts a finished channel to.
#
# **Unset means the whole feature is off** and the dispatcher exits immediately. A deployment
# nobody has given a URL must not half-work: a delivery loop running against an empty string
# would count attempts, widen its backoff and dead-letter every result, and the console would
# show real failures for a system that was never switched on.
#
# The token is optional because their callback currently enforces nothing -- see
# adapters/notify/complaint_callback.py. It is read here so that the day they turn
# authentication on, this is a line in .env rather than a code change.
COMPLAINT_CALLBACK_URL = os.getenv("COMPLAINT_CALLBACK_URL", "")
COMPLAINT_CALLBACK_TOKEN = os.getenv("COMPLAINT_CALLBACK_TOKEN", "")

# --- Storage ---
DB_DSN = os.getenv("DB_DSN", "postgresql://crawler:crawler@localhost:5432/telegram_crawler")
DB_PATH = "crawler.db"   # SQLite file, created automatically

# The ClickHouse settings were here. Removed 2026-08-10 with `db_ch.py`: the server was
# never run, `USE_CLICKHOUSE` defaulted to "true", and every read returned an empty list
# that the Dashboard presented as a search result. See the commit for the measurement.


# --- Runtime tuning overrides ---
# The Control Center writes operator-adjusted crawl knobs to runtime_overrides.json.
# Values there overlay the defaults above so a newly started worker picks them up
# without editing this file. Keys: MESSAGES_PER_CHANNEL, MAX_CHANNELS_PER_RUN,
# REQUEST_DELAY_SECONDS, ENFORCE_NICHE_FILTER. Missing file = defaults unchanged.
RUNTIME_OVERRIDES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime_overrides.json")
_TUNABLE_KEYS = ("MESSAGES_PER_CHANNEL", "MAX_CHANNELS_PER_RUN", "REQUEST_DELAY_SECONDS",
                 "REQUEST_DELAY_MIN", "REQUEST_DELAY_MAX", "ENFORCE_NICHE_FILTER", "RESOLVES_PER_HOUR",
                 "INVITE_CHECKS_PER_HOUR", "FETCH_ADMINS", "FETCH_FULL_CHANNEL", "EXPAND_MIN_RISK")

if os.path.exists(RUNTIME_OVERRIDES_FILE):
    import json as _json
    try:
        with open(RUNTIME_OVERRIDES_FILE, "r", encoding="utf-8") as _f:
            _overrides = _json.load(_f)
        for _key in _TUNABLE_KEYS:
            if _key in _overrides and _overrides[_key] is not None:
                globals()[_key] = _overrides[_key]
    except (ValueError, OSError) as _exc:
        print(f"[config] Ignoring runtime_overrides.json: {_exc}")

