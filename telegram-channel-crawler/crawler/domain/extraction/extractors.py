"""Entity extraction and channel classification for Telegram messages.

The core of the domain layer, and the reason the layering was worth doing: this module was
already pure — stdlib only, no imports from anywhere else in the project — so it was a domain
module in everything but location. Moving it here changed not one byte of its behaviour.

Two distinct jobs currently live together:

- **Extraction** — pulling IOCs out of text: URLs, domains, emails, phones, UPI IDs, crypto
  wallets, plus the folding and normalisation the matchers rely on.
- **Classification** — deciding what a channel *is*: gambling risk scoring, India targeting,
  language, and backup/successor detection.

Splitting them is a sensible follow-up but not free: they share the keyword tables, the
regexes and the folding helpers, so it is an untangling rather than a file split. Doing it
alongside the move would have meant two changes at once with no way to tell which one broke
something.

Nothing here may import psycopg2, telethon, or any of the flat legacy modules;
`.importlinter` enforces that. If a function needs data from outside, it takes it as an
argument — which is what makes every rule in here testable with a plain function call.

Run `python -m crawler.domain.extraction.extractors` for the extraction self-test at the
bottom of the file.
"""

import re
import unicodedata
from urllib.parse import urlparse

from crawler.domain.extraction import phones

# Recognized gambling and betting domains / keywords
GAMBLING_DOMAINS = {
    "stake.com", "1xbet.com", "bc.game", "bcgame.top", "rollbit.com", "roobet.com",
    "cloudbet.com", "betfury.io", "bet365.com", "parimatch.com", "mostbet.com",
    "melbet.com", "pin-up.bet", "winzo.games", "mpl.live", "dream11.com",
    "fairplay.club", "lotus365.com", "sky247.com", "dafabet.com",
    # Mined from crawled gambling channels.
    "betinsidr.com", "casino.sharkroll.io", "rainbet.com", "metawin.com", "one-vv680.com",
    # India-facing betting sites seen in seed channels:
    "fairwin247.co", "fairwin247.com",
}

# Link shorteners: gambling channels route every "PLAY HERE" through these, so the real
# destination never appears as a domain. Recorded so the UI/report can flag that a channel's
# outbound links are deliberately obscured rather than simply absent.
LINK_SHORTENERS = {
    "lkqz.cc", "curt.link", "bit.ly", "tinyurl.com", "cutt.ly", "t.co", "is.gd",
    "rebrand.ly", "shorturl.at", "rb.gy", "s.id", "linktr.ee",
}

# Mainstream platforms every channel links to regardless of what it is. They tell an
# investigator nothing about the operator's own infrastructure and, being the most-mentioned
# domains in the dataset, they push the handful of domains that DO matter off the top of the
# list. Hidden by default in the Investigation view — display only, never excluded from
# extraction or scoring, so the evidence stays in the database.
NOISE_DOMAINS = {
    # Telegram itself (the reference graph already models channel-to-channel links)
    "t.me", "telegram.me", "telegram.org", "telegra.ph", "telesco.pe", "telegram.dog", "tg.me",
    # Social / video
    "youtube.com", "youtu.be", "m.youtube.com", "x.com", "twitter.com", "fixupx.com",
    "vxtwitter.com", "fxtwitter.com", "instagram.com", "facebook.com", "fb.com", "fb.watch",
    "tiktok.com", "vm.tiktok.com", "reddit.com", "redd.it", "threads.net", "pinterest.com",
    "linkedin.com", "snapchat.com", "twitch.tv", "discord.gg", "discord.com", "medium.com",
    # Messaging
    "whatsapp.com", "wa.me", "chat.whatsapp.com", "signal.me",
    # General infrastructure that shows up in any link corpus
    "google.com", "docs.google.com", "drive.google.com", "forms.gle", "goo.gl",
    "github.com", "gist.github.com", "wikipedia.org", "en.wikipedia.org",
    "apple.com", "apps.apple.com", "play.google.com", "microsoft.com", "amazon.com",
    "imgur.com", "gmail.com", "yahoo.com", "cloudflare.com", "archive.org",
}


def is_noise_domain(domain):
    """True for a mainstream platform that carries no investigative signal.

    Matches subdomains too (`www.youtube.com`, `m.facebook.com`), since the extractor stores
    whatever host appeared in the message.
    """
    d = (domain or "").lower().strip().rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    if d in NOISE_DOMAINS:
        return True
    return any(d.endswith("." + n) for n in NOISE_DOMAINS)

# UNAMBIGUOUS gambling / betting anchors. A word-boundary match on ANY of these is a
# genuine gambling signal on its own. This list deliberately EXCLUDES "bet" and "stake":
# those are substrings of ordinary words ("better", "between", "mistake", "stakeholder")
# and core crypto vocabulary ("staking"), and were the dominant false-positive source
# (they fired in 31/33 "High Risk" channels, mostly matching non-gambling words). They now
# live in AMBIGUOUS_TERMS and only corroborate when a real anchor is already present.
GAMBLING_ANCHORS = [
    "casino", "betting", "gambling", "sportsbook", "poker", "roulette", "blackjack",
    "slots", "slot machine", "jackpot", "wager", "parlay", "tipster", "bookie", "punter",
    "lottery", "matka", "satta", "aviator", "jua", "daav", "shart",
    "andar bahar", "teen patti", "ipl betting", "cricket betting", "sure shot",
    "fixed match", "match fixing", "free spins", "freebet", "free bet", "no deposit",
    "deposit bonus", "rakeback", "vip betting",
    # known gambling brand names (also matched as domains below)
    "1xbet", "bcgame", "bc.game", "rollbit", "roobet", "cloudbet", "betfury",
    "parimatch", "mostbet", "melbet", "dafabet",
    # Crash-game / "prediction" gambling — the dominant format in India-facing channels.
    # Mined from real seed channels (Aviator/Mines signal groups): these operate as
    # "signal" feeds telling users when to enter/exit a round, and none of the older
    # casino vocabulary appears, so without these a live gambling channel scored ~12/100.
    "1win", "1 win", "jetx", "jet x", "spribe", "crash game", "cashout", "cash out",
    "color prediction", "colour prediction", "wingo", "tiranga", "daman game", "jalwa",
    "big small", "dragon tiger", "lucky jet", "plinko", "mines game",
]

# Structural betting notation — format, not vocabulary. Bookmakers and tipster channels
# quote lines and odds in shapes that ordinary text never produces: "Over 269.5",
# "@ Evens", "1.29x". Mined from seed channels where these appeared 275 times while the
# keyword lexicon matched almost nothing.
BETTING_NOTATION = {
    "over_under_line": re.compile(r'(?<!\w)(over|under)\s+\d+\.\d+(?!\w)', re.IGNORECASE),
    "decimal_odds": re.compile(r'@\s*(evens|\d+\.\d+)(?!\w)', re.IGNORECASE),
    "crash_multiplier": re.compile(r'(?<!\w)\d+\.\d+\s*x(?!\w)', re.IGNORECASE),
}

# India-facing bookmaker BRAND names. These are simultaneously the strongest gambling anchor
# and an India-targeting signal: Mahadev Book and Reddy Anna are illegal betting syndicates,
# not merely Indian-flavoured vocabulary. Previously this pattern fed detect_india_targeting
# ONLY, so a channel titled "MAHADEV BOOK" whose messages named `mahadev` 121 times scored
# ZERO gambling risk and was labelled "Low Risk / Clean" — the brand was read as a geography
# hint. It is a regex rather than a GAMBLING_ANCHORS entry because it must match brand-derived
# domains/handles too (mahadevself.com, reddybook1.games), which word-boundary matching misses.
#
# "mahadev", "radhe" and "murliwala" are deliberately NOT matched bare: Mahadev is Shiva,
# Radhe is Krishna-adjacent and Murliwala is Krishna the flute-bearer -- all everyday words in
# Hindi devotional text. Only the brand forms (mahadev book / mahadevself / radhe exch /
# murliwala365 ...) count, so a religious channel is never scored as a betting syndicate. Same
# reasoning keeps "fair play" (two words, sportsmanship) out while "fairplay" (one word, the
# bookmaker) stays in.
#
# `365` is a qualifier rather than part of one brand: lotus365 is listed unambiguously above,
# and a root plus that suffix is a bookmaker in every form seen (murliwala365.com). Measured
# over the corpus: 317 messages carry the murliwala root and 316 match the brand form; the one
# that does not is a bare mention inside a betting message ("Bet on lcplay on murliwala"). No
# devotional use of the root exists in the corpus at all.
INDIAN_BOOKMAKER_RE = re.compile(
    r'(?<!\w)('
    # Unambiguous brand names — no ordinary-language reading.
    r'lotus ?365|fairplay|fairwin|sky ?247|reddy ?anna|reddy ?book|khelo ?24|rajabets|'
    r'crickex|baji ?live|betbarter|playinexch|diamondexch|lords ?exch|world ?777|betdaily|dpboss'
    # Roots that are ordinary words on their own: require a betting qualifier.
    r'|(?:mahadev|radhe|murliwala) ?(?:book|self|exch|exchange|app|(?:new)?ids?|online|game|bet|win|365)'
    r')\w*', re.IGNORECASE)

# Ambiguous terms shared by gambling, crypto trading and ordinary commerce. On their OWN
# these never raise the gambling score (that was the false-positive bug); they only add
# corroborating points when a GAMBLING_ANCHOR / gambling domain is also present.
AMBIGUOUS_TERMS = [
    "bet", "stake", "odds", "bonus", "promo code", "promocode", "referral", "cashback",
    "guaranteed win", "100% win", "money", "paisa",
    "deposit", "withdraw", "withdrawal", "wallet", "balance", "credit", "payout",
    "payment", "paytm", "upi",
]

# Crypto token-trading / DeFi vocabulary — a "just crypto, not gambling" signal, scored
# on its own orthogonal axis (crypto_score) so a token-shilling channel is classified
# "Crypto (non-gambling)" instead of being mislabelled gambling.
CRYPTO_KEYWORDS = [
    "token", "presale", "pre-sale", "market cap", "mcap", "liquidity", "liquidity pool",
    "airdrop", "whitelist", "tokenomics", "holders", "listing", "listed on", "delisted",
    "dex", "cex", "defi", "staking", "yield farm", "moonshot", "memecoin", "meme coin",
    "altcoin", "shitcoin", "hodl", "blockchain", "web3", "smart contract",
    "contract address", "buy signal", "trading signal", "pump", "moon", "ath",
    "bullish", "bearish", "usdt", "btc", "eth", "bnb", "sol", "bsc", "trx", "erc20", "bep20",
]

# Crypto analytics / DEX / block-explorer domains — a strong "just crypto" signal.
CRYPTO_DOMAINS = {
    "dexscreener.com", "geckoterminal.com", "dexview.com", "dextools.io", "pump.fun",
    "birdeye.so", "coinmarketcap.com", "coingecko.com", "etherscan.io", "bscscan.com",
    "solscan.io", "poocoin.app", "dexlab.space", "dex.coinmarketcap.com",
}

SCRIPT_LANGS = [
    (re.compile(r'[\u0900-\u097F]'), "Hindi / Devanagari"),
    (re.compile(r'[\u0980-\u09FF]'), "Bengali"),
    (re.compile(r'[\u0C00-\u0C7F]'), "Telugu"),
    (re.compile(r'[\u0B80-\u0BFF]'), "Tamil"),
    (re.compile(r'[\u0A80-\u0AFF]'), "Gujarati"),
    (re.compile(r'[\u0C80-\u0CFF]'), "Kannada"),
    (re.compile(r'[\u0D00-\u0D7F]'), "Malayalam"),
    (re.compile(r'[\u0A00-\u0A7F]'), "Punjabi"),
    (re.compile(r'[\u0400-\u04FF]'), "Russian / Cyrillic"),
    (re.compile(r'[\u0600-\u06FF]'), "Arabic"),
]

# --- Telegram reference patterns -------------------------------------------------------
# Shared by worker.extract_refs (discovery) and detect_promotion_context (below), so the
# backfill scores exactly the references the crawler recorded edges for.
# Public links come in several host aliases: t.me, telegram.me, telegram.dog.
_TG_HOST = r"(?:t\.me|telegram\.me|telegram\.dog)"
TME_LINK_RE = re.compile(
    rf"(?:https?://)?(?:www\.)?{_TG_HOST}/(?!joinchat/|\+|c/|s/)([A-Za-z0-9_]{{4,}})",
    re.IGNORECASE,
)
MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9_]{4,})")
INVITE_LINK_RE = re.compile(
    rf"(?:https?://)?(?:www\.)?{_TG_HOST}/(?:joinchat/|\+)([a-zA-Z0-9_-]+)",
    re.IGNORECASE,
)
WHATSAPP_LINK_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(wa\.me/|wa\.link/)([a-zA-Z0-9_-]+)",
    re.IGNORECASE,
)

# Names that are never a crawlable channel:
#  - group-wide mentions (@everyone / @admin ...)
#  - Telegram system paths that appear as t.me/<path> (t.me/share/url, t.me/addstickers/...)
RESERVED_MENTIONS = {
    # group mentions
    "everyone", "all", "here", "admin", "admins", "channel", "group", "members",
    # t.me system paths
    "share", "addstickers", "addemoji", "proxy", "socks", "setlanguage", "bg",
    "addtheme", "confirmphone", "login", "iv", "msg", "tg", "joinchat", "addlist",
}


def is_reserved_mention(name):
    return bool(name) and name.lower() in RESERVED_MENTIONS


def is_bot_username(name):
    """Telegram bot usernames must end in 'bot' (case-insensitive)."""
    return bool(name) and name.lower().endswith("bot")


# Legal public @username: letter-led, [A-Za-z0-9_], 5-32 chars total.
_USERNAME_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{4,31}")


def structural_is_invite(identifier):
    """Fallback invite/username guess used only when the DB has no recorded type.

    '-' is illegal in usernames, and anything not matching the username grammar can't be a
    public handle — either is treated as an invite hash. A t.me/+ link is always an invite.
    Used by `worker.resolve_is_invite`, which trusts the discovery-time observation type and
    only falls back to this guess when the identifier was never observed with one.
    """
    if not identifier:
        return False
    s = identifier.strip()
    if INVITE_LINK_RE.fullmatch(s):
        return True
    if s.startswith("@"):
        return False
    if "-" in s:
        return True
    return not _USERNAME_RE.fullmatch(s)


def extract_refs(text):
    """Every channel reference in a message: links, @mentions, invites, WhatsApp numbers.

    Returns a sorted list of (obs_type, identifier, edge_type) tuples. This is discovery —
    every reference found becomes an observation and an edge — as opposed to
    `detect_promotion_context` below, which asks the narrower question of which references
    are being promoted as a *backup* channel.
    """
    if not text:
        return []
    found = set()
    for username in TME_LINK_RE.findall(text):
        if not is_reserved_mention(username):
            found.add(("PUBLIC_USERNAME", username.lower(), "link"))
    for username in MENTION_RE.findall(text):
        if not is_reserved_mention(username):
            found.add(("PUBLIC_USERNAME", username.lower(), "mention"))
    for invite_hash in INVITE_LINK_RE.findall(text):
        found.add(("PRIVATE_INVITE", invite_hash, "invite"))
    for domain, handle in WHATSAPP_LINK_RE.findall(text):
        found.add(("WHATSAPP_LINK", f"{domain.lower()}{handle}", "whatsapp"))
    return sorted(found)


# Regular Expressions
# A URL is one run of non-space characters after a recognisable prefix, ending on a character
# that can plausibly end a URL.
#
# **This replaced a Gruber-style pattern that hung the entire crawl.** The old body was
# `(?:[^\s()<>]+|\(...\))+` — a repetition wrapping a repetition over overlapping character
# classes, so a k-character run could be split 2^(k-1) ways and the engine tried all of them
# whenever the trailing assertion failed. On 2026-08-06 all three workers sat at 100% CPU for
# 45 minutes on one message, having claimed a task and stopped: no error, no log line, a queue
# that simply never moved. The trigger was a hidden `textUrl` href containing a nested URL in
# parentheses — `…#signup%20(https://…#signup)` — which only ever appears in
# `text_for_extraction`, never in the stored message body, which is why nothing showed it
# before.
#
# The flat form cannot backtrack that way: one greedy run, one single-character tail.
# Verified against the live corpus before replacing it — identical output on 40,000 general
# messages and 8,000 enriched (message + hidden link URLs), 413 of 417 on messages whose URLs
# contain parentheses, and 0.00001s on the input that used to run forever.
#
# `*` is excluded from the tail as well as the bracket characters: without it a markdown link
# like `…/token):**` ended the match on the asterisk and swallowed `):**` into the URL.
URL_RE = re.compile(
    r"(?i)\b((?:https?://|www\d{0,3}[.]|[a-z0-9.\-]+[.][a-z]{2,4}/)"
    r"[^\s<>«»“”‘’]*"
    r"[^\s`!*()\[\]{};:'\".,<>?«»“”‘’])"
)
EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")

# Bare host with no scheme and no path ("Predict On FairWin247.co"). URL_RE requires a
# trailing "/" for schemeless hosts, so plain-text site names — the way gambling channels
# usually name their platform — were never extracted. Limited to a known TLD set so ordinary
# prose ("etc.The", "No.1") can't match, and not preceded by @ or / so emails and URLs
# already handled above are not double-counted.
_DOMAIN_TLDS = (
    "com|net|org|co|io|in|cc|xyz|club|live|bet|casino|games|game|win|vip|pro|site|online|"
    "top|tv|app|fun|biz|info|ru|uk|me|link|shop|store|world|life|asia|space|website"
)
BARE_DOMAIN_RE = re.compile(
    rf"(?<![@/\w.])((?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+(?:{_DOMAIN_TLDS}))(?![\w@])",
    re.IGNORECASE,
)
PHONE_RE = re.compile(r"\+?[1-9]\d{1,14}") # Basic E.164-like but relaxed for text

# Crypto Wallet patterns
# BTC (P2PKH, P2SH, Bech32)
BTC_RE = re.compile(r"\b(?:[13]{1}[a-km-zA-HJ-NP-Z1-9]{25,34}|bc1[a-z0-9]{39,59})\b")
# ETH and BSC (ERC-20, BEP-20)
ETH_RE = re.compile(r"\b0x[a-fA-F0-9]{40}\b")
# TRX (TRC-20)
TRX_RE = re.compile(r"\bT[A-Za-z1-9]{33}\b")
# LTC
LTC_RE = re.compile(r"\b(?:[LM3]{1}[a-km-zA-HJ-NP-Z1-9]{26,33}|ltc1[a-z0-9]{39,59})\b")

# --- UPI (Indian instant-payment VPAs) ---------------------------------------------
# A UPI ID ("VPA") looks like  9876543210@ybl  /  merchant.name@okhdfcbank  — i.e.
# <identifier>@<psp-handle> with NO dot+TLD in the handle, which is what distinguishes it
# from an email address (EMAIL_RE requires a trailing .tld, so it never matches these).
# UPI IDs are the primary deposit rail for Indian gambling channels, so they are a
# first-class IOC: they tie a channel to a real, traceable bank/merchant account.
# Matching is restricted to the known PSP handle list below to keep precision high
# (a bare "word@word" pattern would false-positive on truncated emails and handles).
UPI_PSP_HANDLES = {
    # PhonePe / Google Pay / Paytm / Amazon / BHIM
    "ybl", "ibl", "axl", "apl", "upi", "paytm", "ptaxis", "ptsbi", "ptyes", "pthdfc",
    "okaxis", "okhdfcbank", "okicici", "oksbi", "yapl", "rapl", "abfspay",
    # Bank handles
    "axisbank", "hdfcbank", "icici", "sbi", "kotak", "yesbank", "yesbankltd", "indus",
    "idfcbank", "idfcfirst", "federal", "fbl", "cnrb", "barodampay", "barodapay",
    "pnb", "unionbank", "uboi", "ubi", "uco", "cboi", "citi", "dbs", "rbl", "sib",
    "tmb", "kbl", "kvb", "dlb", "csbpay", "jkb", "equitas", "ausfb", "utbi", "allbank",
    "psb", "obc", "mahb", "iob", "andb", "vijb", "corp", "syndicate", "denabank",
    # Fintech / neobank
    "slice", "jupiteraxis", "fam", "naviaxis", "timecosmos", "waaxis", "freecharge",
    "airtel", "jio", "mobikwik", "cred", "sliceaxis", "omni", "goaxb", "superyes",
}
# identifier@handle — handle must be a bare word (no dot), validated against the list above.
UPI_RE = re.compile(r"\b([a-zA-Z0-9][a-zA-Z0-9._-]{1,48})@([a-zA-Z][a-zA-Z0-9]{1,20})\b")
# upi://pay?pa=<vpa>&... deep links (also what UPI QR codes encode)
UPI_LINK_RE = re.compile(r"upi://[^\s]*[?&]pa=([^\s&]+)", re.IGNORECASE)


def extract_upi_ids(text):
    """Extract Indian UPI IDs (VPAs) from text, including upi:// deep links / QR payloads.

    Returns a sorted list of lowercased VPAs. Only handles on UPI_PSP_HANDLES are accepted,
    which keeps emails and stray @mentions out. Safe to run on OCR output as well as raw text.
    """
    if not text:
        return []
    found = set()
    for m in UPI_LINK_RE.finditer(text):
        vpa = m.group(1).strip().lower()
        if "@" in vpa:
            found.add(vpa)
    for m in UPI_RE.finditer(text):
        ident, handle = m.group(1), m.group(2).lower()
        if handle in UPI_PSP_HANDLES:
            found.add(f"{ident.lower()}@{handle}")
    return sorted(found)


def extract_entities(text, *, entities=()):
    """
    Scans the input text for IOCs (Indicators of Compromise) and entities.
    Returns a dictionary of normalized lists:
    {
        "urls": [...],
        "domains": [...],
        "emails": [...],
        "phones": [...],
        "phone_hits": (PhoneHit, ...),
        "upi_ids": [...],
        "crypto_wallets": [{"type": "BTC", "address": "..."}, ...]
    }

    `entities` is the message's Telegram entity list as stored (dicts with a `_` key, i.e.
    Telethon's `to_dict()` shape). Optional, because plenty of callers have only text — but
    passing it is worth doing: `MessageEntityPhone` is Telegram's own phone detection and is
    by far the broadest source, 482 distinct numbers against 104 for the regex rules.
    """
    if not text:
        return {"urls": [], "domains": [], "emails": [], "phones": [], "phone_hits": (),
                "upi_ids": [], "crypto_wallets": []}

    results = {
        "urls": set(),
        "domains": set(),
        "emails": set(),
        "phones": set(),
        "upi_ids": set(),
        "crypto_wallets": []
    }
    
    # 1. URLs and Domains
    for match in URL_RE.finditer(text):
        url = match.group(1)
        if not url.startswith("http"):
            url = "http://" + url
        try:
            parsed = urlparse(url)
            domain = parsed.netloc.lower()
            if domain.startswith("www."):
                domain = domain[4:]
            if domain:
                # Don't track t.me as standard external domains to avoid noise
                if domain not in ("t.me", "telegram.me", "telegram.dog"):
                    results["domains"].add(domain)
                    results["urls"].add(url)
        except Exception:
            pass
            
    # 1b. Bare domains with no scheme and no path — e.g. "Predict On FairWin247.co".
    # URL_RE only matches a schemeless host when it is followed by "/", so betting sites
    # named in plain text (172 mentions of FairWin247.co in one seed channel) were missed
    # entirely. Restricted to a known TLD set to avoid matching sentence punctuation.
    for m in BARE_DOMAIN_RE.finditer(text):
        domain = m.group(1).lower().rstrip('.')
        if domain.startswith("www."):
            domain = domain[4:]
        if domain and domain not in ("t.me", "telegram.me", "telegram.dog"):
            results["domains"].add(domain)

    # 2. Emails
    for match in EMAIL_RE.finditer(text):
        results["emails"].add(match.group(0).lower())

    # 2b. UPI IDs (Indian payment VPAs) — the deposit rail for Indian gambling channels.
    # Matched against the known PSP handle list, so emails never leak in here.
    results["upi_ids"].update(extract_upi_ids(text))


    # 3. Phones — see `extraction/phones.py`, which owns the rules and the reasons for them.
    # The rule that used to live here required the '+' glued to contiguous digits, so every
    # number a human actually typed ("+91 93521 08965") was missed; it found 47 numbers in
    # the whole corpus, one of them Indian.
    #
    # `phone_hits` carries the source alongside each number so a certainty (a wa.me link) is
    # distinguishable from an inference (a bare number beside the word "contact"). `phones`
    # stays a plain list of E.164 strings for the callers that only want the values.
    phone_hits = phones.extract(text, entities=entities)
    results["phone_hits"] = phone_hits
    results["phones"].update(h.e164 for h in phone_hits)


    # 4. Crypto Wallets
    wallet_seen = set()
    
    def add_wallet(w_type, address):
        if address not in wallet_seen:
            wallet_seen.add(address)
            results["crypto_wallets"].append({"type": w_type, "address": address})
            
    for match in BTC_RE.finditer(text):
        add_wallet("BTC", match.group(0))
    for match in ETH_RE.finditer(text):
        add_wallet("ETH", match.group(0))
    for match in TRX_RE.finditer(text):
        add_wallet("TRX", match.group(0))
    for match in LTC_RE.finditer(text):
        add_wallet("LTC", match.group(0))
        
    # Convert sets to lists
    results["urls"] = list(results["urls"])
    results["domains"] = list(results["domains"])
    results["emails"] = list(results["emails"])
    results["phones"] = list(results["phones"])
    results["upi_ids"] = sorted(results["upi_ids"])

    return results

# --- India-targeting detection -----------------------------------------------------
# The niche is gambling aimed at INDIAN users. Language alone doesn't tell us that: most
# such channels operate in English or Hinglish (Latin script), so detect_language reports
# "English" for them. These signals detect the audience instead of the script.
#
# STRONG signals are sufficient on their own — they are near-impossible for a non-India
# channel to produce. WEAK signals are suggestive but noisy in isolation (international
# crypto channels quote INR prices, and "cricket" appears worldwide), so two are required.
# STRONG — a single occurrence is conclusive. These cannot plausibly appear in a channel
# that is not addressing Indians: Indic script, India-only betting games, and the India-only
# interbank rails (IFSC/NEFT/RTGS/IMPS are RBI systems that exist nowhere else).
INDIA_STRONG_SIGNALS = {
    "indic_script": re.compile(
        r'[ऀ-ॿঀ-৿਀-੿઀-૿'
        r'஀-௿ఀ-౿ಀ-೿ഀ-ൿ]'),
    "indian_gambling_vocab": re.compile(
        r'(?<!\w)(satta|matka|teen ?patti|andar ?bahar|rummy|jua|daav|kalyan|milan day|'
        r'dpboss|sattaking|satta king)(?!\w)', re.IGNORECASE),
    "india_banking_rails": re.compile(r'(?<!\w)(ifsc|neft|rtgs|imps)(?!\w)', re.IGNORECASE),
}
# MEDIUM — Indian in flavour but individually quotable by outsiders, so a single passing
# mention proves nothing (a fintech NEWS channel reporting on UPI is not targeting gamblers).
# Requires repetition, or corroboration from a weak signal.
# NOTE: "google pay" was REMOVED — it is a global product, and every crypto wallet channel
# lists "Apple Pay / Google Pay" as payment methods; it produced most of the false positives.
INDIA_MEDIUM_SIGNALS = {
    "upi_mentions": re.compile(r'(?<!\w)(upi|paytm|phonepe|phone ?pe|gpay|bhim)(?!\w)', re.IGNORECASE),
    "hinglish": re.compile(
        r'(?<!\w)(bhai|paisa|paise|jeeto|kamao|khelo|kamai|milega|kaise|karo|'
        r'lagao|jitne|rupaye|hazar|lakh)(?!\w)', re.IGNORECASE),
    # India-focused bookmakers only. Global brands that merely also operate in India
    # (Parimatch, 1xBet, Betway) live in the WEAK set — Parimatch is Russian/Ukrainian and
    # was flagging Russian-language crypto channels as India-targeting.
    # Defined once at module level because it is ALSO a gambling anchor — see
    # INDIAN_BOOKMAKER_RE below and its scoring block in analyze_channel.
    "indian_bookmaker": INDIAN_BOOKMAKER_RE,
    # IPL is the *Indian* Premier League and Indian domestic teams — India-specific, unlike
    # generic "cricket" (played across the UK/Australia/Pakistan too), which stays weak.
    # Trailing chars allowed for hashtag forms (#IPL2026).
    "indian_cricket": re.compile(r'(?<!\w)(ipl|rcb|csk|kkr|mumbai indians|chennai super|'
                                 r'rajasthan royals|delhi capitals|gujarat titans)\w*', re.IGNORECASE),
}
# WEAK — suggestive only; international channels produce these routinely.
INDIA_WEAK_SIGNALS = {
    "rupee_inr": re.compile(r'(₹|(?<!\w)INR(?!\w)|(?<!\w)rupees?(?!\w)|(?<!\w)rs\.?\s?\d)', re.IGNORECASE),
    # Generic cricket (also UK/Australia/Pakistan) stays weak; India-specific leagues/teams
    # live in INDIA_MEDIUM_SIGNALS above. Trailing chars allowed for hashtags (#T20WorldCup).
    "cricket": re.compile(r'(?<!\w)(cricket|t20|odi|test match)\w*', re.IGNORECASE),
    "in_domain": re.compile(r'\b[a-z0-9-]+\.in\b', re.IGNORECASE),
    "global_bookmaker": re.compile(r'(?<!\w)(parimatch|1xbet|betway|melbet|dafabet|mostbet)(?!\w)',
                                   re.IGNORECASE),
}

# A real UPI VPA (e.g. 98765@ybl) is conclusive on its own — see extract_upi_ids.
def detect_india_targeting(text):
    """Does this channel target an Indian audience? Returns (bool, [signal names]).

    Strict by design (LABELLING only — crawl expansion is deliberately not gated on this).
    Decision rule, tuned against manually reviewed channels:
      * any STRONG signal, or a real UPI VPA          -> yes
      * a MEDIUM signal occurring 3+ times            -> yes  (repetition, not a passing mention)
      * a MEDIUM signal plus 2+ WEAK signals          -> yes
      * anything less                                 -> no
    """
    if not text:
        return False, []
    matched, decisive = [], False

    for name, rx in INDIA_STRONG_SIGNALS.items():
        if rx.search(text):
            matched.append(name)
            decisive = True
    if extract_upi_ids(text):
        matched.append("upi_vpa")
        decisive = True

    medium_total = 0
    for name, rx in INDIA_MEDIUM_SIGNALS.items():
        n = len(rx.findall(text))
        if n:
            matched.append(f"{name}×{n}")
            medium_total += n

    weak = [name for name, rx in INDIA_WEAK_SIGNALS.items() if rx.search(text)]
    matched.extend(weak)

    ok = decisive or medium_total >= 3 or (medium_total >= 1 and len(weak) >= 2)
    return ok, matched


def detect_language(text):
    if not text or not text.strip():
        return "Unknown"
    for regex, lang in SCRIPT_LANGS:
        if regex.search(text):
            return lang
    if len(re.findall(r'[a-zA-Z]', text)) > 0:
        return "English"
    return "Multilingual / Other"

def fold_text(text):
    """Unicode-fold then lowercase — the entry point for ALL keyword matching.

    Gambling operators style their posts with Unicode look-alike alphabets, most often the
    MATHEMATICAL BOLD block (U+1D400+): "𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊", "𝐖𝐇𝐀𝐓𝐒𝐀𝐏𝐏". str.lower() is a
    NO-OP on those code points and [a-z] never matches them, so every keyword list, the India
    detector and the niche gate were blind to text that reads as plain English to a human.
    NFKC maps them back to ASCII ("now mahadev book merged with reddy anna book"), and also
    folds full-width forms and ligatures.

    Matching only — never store the folded form; raw_text must stay verbatim as evidence.
    """
    return unicodedata.normalize("NFKC", text or "").lower()

def _normalize_text(text):
    return re.sub(r'[^a-z0-9\s]', '', fold_text(text))

def _wb(keyword, text):
    """Word-boundary containment test: True iff `keyword` appears as a whole token in `text`.

    This is the core fix for the crypto/gambling false positives — the old code used plain
    substring matching (`keyword in text`), so 'bet' matched 'better'/'between'/'alphabet'
    and 'stake' matched 'mistake'/'staking'/'stakeholder'. Word boundaries stop those."""
    return re.search(rf"(?<!\w){re.escape(keyword)}(?!\w)", text) is not None

def _match_keywords(keywords, raw_text, norm_text):
    """Return the keywords that occur as whole tokens in the text.

    Checks the raw lowercased text and also a punctuation-stripped 'norm' form (so 'bc.game'
    matches 'bc game' and vice-versa), always with word boundaries — never substrings."""
    hits = []
    for kw in keywords:
        k = kw.lower().strip()
        if not k:
            continue
        if _wb(k, raw_text):
            hits.append(kw)
            continue
        kn = _normalize_text(k)
        if kn and kn != k and _wb(kn, norm_text):
            hits.append(kw)
    return sorted(set(hits))

# ============================================================ backup / successor channels
#
# A gambling channel that expects to be banned names its successor in advance — "backup
# channel @xyz", "if this one is deleted join @xyz". That successor is the single most
# valuable target in the dataset and the pipeline is structurally blind to it:
#
#   * It is empty today, so once crawled it scores Low/Unassessed and drops out of every
#     med/high-risk view the team works from.
#   * It is usually named ONCE, as a bare @mention, so schedule_new_targets defers it
#     (a single uncorroborated mention is not promoted) and it is never crawled at all.
#
# The moment the main channel is banned, traffic moves there and the trail is gone. So the
# phrase around the link is the signal, and it has to be read at the point of reference.

# Phrases that make a reference a *succession* claim rather than ordinary cross-promotion.
# Matching runs over the punctuation-stripped, unicode-folded form, so styling and separators
# ("𝗕𝗔𝗖𝗞𝗨𝗣 ➤ 𝗖𝗛𝗔𝗡𝗡𝗘𝗟") cannot hide a phrase.
#
# Both lists are deliberately PRECISION-FIRST, and that is a measured decision, not caution:
# the first draft included the obvious single words and they were checked against all 207k
# stored messages. Bare "reserve" matched 57 times and was wrong every time (Federal Reserve,
# petroleum reserve, cash reserves); "mirror", "spare" and "alternative" were wrong in every
# sampled case; "banned" matched moderation logs ("@x has banned @y") which mean the exact
# opposite; "main channel" is self-branding. Those terms are omitted on the evidence. A false
# backup flag is not free — it raises crawl priority and spends the scarce resolve budget.
BACKUP_PHRASES_STRONG = [
    # Explicit naming of the successor
    "backup channel", "back up channel", "backup chanel", "bkp channel", "backup link",
    "backup id", "backup account", "join backup", "reserve channel", "mirror channel",
    "second channel", "2nd channel", "another channel", "alternate channel",
    "alternative channel", "spare channel", "new channel link", "official backup",
    # Conditional-on-ban succession
    "if this channel", "if channel banned", "if channel deleted", "if this get banned",
    "if this gets banned", "if this is deleted", "if this gets deleted",
    "channel banned join", "channel gets banned", "channel is banned", "channel deleted join",
    "channel closed join", "in case this channel", "in case of ban", "after ban join",
    "when banned join", "if i get banned", "if we get banned", "before ban join",
    "if anything happens to this channel",
    # Hinglish / transliterated Hindi — the niche is India-targeting, and operators switch
    # script freely. fold_text() already NFKC-folds, so these match in Latin transliteration.
    "channel band ho", "band ho jaye", "band ho jata", "naya channel", "dusra channel",
    "doosra channel", "purana channel band",
]
BACKUP_PHRASES_MEDIUM = [
    "backup", "backups", "back up", "bkp", "shifted to", "shifting to",
]

# How far from the link a phrase can sit and still be about it. The brief was 5-10 words
# before the link; words after it count too (a link followed by "backup channel" is the same
# claim) but score lower, and the near window scores highest.
BACKUP_NEAR_WORDS = 5
BACKUP_FAR_WORDS = 10


def _word_spans(index_map, start, end):
    """Word indices covering the character span [start, end) of the normalized text."""
    lo = hi = None
    for i, (ws, we) in enumerate(index_map):
        if we > start and ws < end:
            lo = i if lo is None else lo
            hi = i
    return lo, hi


def _fold_traced(text):
    """fold_text(), plus a map from every folded character back to its index in `text`.

    NFKC is not length-preserving (ﬁ → fi), so matching on the folded form and then slicing
    the original by the same offsets would corrupt identifiers. Private invite hashes are
    case-sensitive, so the identifier must come from the original text — hence the trace.
    """
    chars, origin = [], []
    for i, ch in enumerate(text):
        for c in unicodedata.normalize("NFKC", ch).lower():
            chars.append(c)
            origin.append(i)
    origin.append(len(text))          # sentinel so an end offset always maps
    return "".join(chars), origin


def detect_promotion_context(text):
    """Finds references that are being promoted as a *backup / successor* channel.

    Returns a list of dicts: {identifier, kind, promo_kind, keyword, distance, before,
    confidence, snippet}. `promo_kind` is "backup" for a succession claim and "successor_hint"
    for the weaker tier; anything unmatched is simply not returned.

    Reads the phrase window around each reference rather than the message as a whole: a post
    can promote five channels and call only one of them the backup, and attributing the word
    to the wrong link is worse than missing it.
    """
    if not text:
        return []
    folded, origin = _fold_traced(text)            # unicode-styled text → plain lowercase
    norm = re.sub(r"[^a-z0-9\s]", " ", folded)     # punctuation → space, offsets unchanged

    # Word tokens with their character offsets, so a hit can be measured in words-from-link.
    index_map = [(m.start(), m.end()) for m in re.finditer(r"\S+", norm)]
    if not index_map:
        return []

    # Every reference occurrence, with where it sits in the text. Identifiers are sliced out
    # of the ORIGINAL text: an invite hash like AbCdEf is case-sensitive and would not match
    # the stored observation if taken from the lowercased form.
    refs = []
    for rx, kind in ((TME_LINK_RE, "PUBLIC_USERNAME"), (MENTION_RE, "PUBLIC_USERNAME"),
                     (INVITE_LINK_RE, "PRIVATE_INVITE")):
        for m in rx.finditer(folded):
            gs, ge = m.span(1)
            ident = text[origin[gs]:origin[ge]]
            if kind == "PUBLIC_USERNAME":
                ident = ident.lower()
            if ident:
                refs.append((ident, kind, m.start(), m.end()))
    if not refs:
        return []

    # Where each phrase occurs, in word indices. Words are joined with \s+ rather than a
    # literal space: normalization turns every punctuation mark into a space, so "BACKUP ➤
    # CHANNEL" becomes "backup   channel" and a single-space pattern would never match it.
    def phrase_hits(phrases):
        hits = []
        for phrase in phrases:
            pattern = r"\s+".join(re.escape(w) for w in phrase.split())
            for m in re.finditer(rf"(?<!\w){pattern}(?!\w)", norm):
                lo, hi = _word_spans(index_map, m.start(), m.end())
                if lo is not None:
                    hits.append((phrase, lo, hi))
        return hits

    strong_hits = phrase_hits(BACKUP_PHRASES_STRONG)
    medium_hits = phrase_hits(BACKUP_PHRASES_MEDIUM)
    if not strong_hits and not medium_hits:
        return []

    out = {}
    for ident, kind, cstart, cend in refs:
        rlo, rhi = _word_spans(index_map, cstart, cend)
        if rlo is None:
            # The link's own characters were stripped by normalization; fall back to the
            # nearest word boundary so a t.me/x link still gets a window.
            rlo = rhi = min(range(len(index_map)), key=lambda i: abs(index_map[i][0] - cstart))

        best = None
        for tier, hits, base in (("backup", strong_hits, 0.75),
                                 ("successor_hint", medium_hits, 0.40)):
            for phrase, plo, phi in hits:
                before = phi <= rlo
                distance = (rlo - phi) if before else (plo - rhi)
                if distance < 0 or distance > BACKUP_FAR_WORDS:
                    continue
                # Nearer is stronger, and before the link beats after — "backup channel @x"
                # is a claim; "@x … backup" two sentences later is a guess. Proximity decays
                # smoothly so the adjacent link outranks one four words away.
                proximity = 1.0 - distance / (BACKUP_FAR_WORDS + 1)
                score = base + 0.25 * proximity + (0.10 if before else -0.10)
                cand = {"identifier": ident, "kind": kind, "promo_kind": tier,
                        "keyword": phrase, "distance": distance, "before": before,
                        "confidence": round(min(score, 1.0), 2)}
                if best is None or cand["confidence"] > best["confidence"]:
                    best = cand
        if not best:
            continue
        # A verbatim window of the original text — this is what an analyst reads to agree
        # or disagree with the flag, so it must be the real message, not the folded form.
        oc_start, oc_end = origin[cstart], origin[min(cend, len(origin) - 1)]
        best["snippet"] = " ".join(text[max(0, oc_start - 160):oc_end + 160].split())
        prev = out.get(ident)
        if prev is None or best["confidence"] > prev["confidence"]:
            out[ident] = best
    return sorted(out.values(), key=lambda r: -r["confidence"])


def analyze_channel(title, username, description, message_texts, media_count, extracted_domains):
    """Scores a channel and returns (language, risk_score, classifier_result, reasons).

    `reasons` is a list of STRUCTURED evidence dicts (stored as JSONB) so the dashboard can
    group the incriminating evidence by severity band — the 3-tier risk architecture:

        {
          "severity": "strong" | "moderate" | "contextual" | "info",
          "category": short label (e.g. "Gambling terms in name/bio"),
          "detail":   full sentence for humans,
          "matched":  [the actual keywords/domains that fired] (may be empty),
          "points":   how much this contributed to the score,
        }

    Gambling and crypto are scored on SEPARATE axes so token-trading channels (which share
    financial vocabulary like deposit/wallet/stake with betting channels) are labelled
    "Crypto (non-gambling)" instead of being mislabelled gambling. risk_score is the GAMBLING
    risk only; a crypto-only channel therefore scores low and drops out of the gambling views.

    Older channels may still carry the legacy flat list[str] format until re-classified;
    the UI handles both (see _reason_text / severity grouping in app.py).
    """
    # fold_text (NFKC + lower), not .lower(): stylized Unicode alphabets are invisible to
    # plain lowercasing — see fold_text.
    combined_meta = fold_text(f"{username} {title} {description}")
    norm_meta = _normalize_text(combined_meta)

    combined_messages = fold_text(" ".join(message_texts))
    norm_messages = _normalize_text(combined_messages)
    full_text = f"{combined_meta} {combined_messages}"
    norm_full = f"{norm_meta} {norm_messages}"

    language = detect_language(f"{title} {description} {' '.join(message_texts[:10])}")

    score = 0           # gambling risk
    crypto_score = 0    # orthogonal: crypto-trading signal (does NOT feed gambling risk)
    reasons = []

    def add(severity, category, detail, points, matched=None):
        reasons.append({
            "severity": severity,
            "category": category,
            "detail": detail,
            "matched": sorted(set(matched)) if matched else [],
            "points": points,
        })

    # ── Gambling: unambiguous anchors in metadata / messages ─────────────────────────
    anchors_meta = _match_keywords(GAMBLING_ANCHORS, combined_meta, norm_meta)
    if anchors_meta:
        score += 35
        add("strong", "Gambling terms in name / username / bio",
            "The channel's own title, @username or bio contains explicit gambling/betting terms.",
            35, anchors_meta)

    # Score message anchors by VOCABULARY BREADTH, not presence or frequency. Measured against
    # manually reviewed channels: real gambling operations use varied terminology (5-13 distinct
    # anchors), while false positives hinge on a single word used in an unrelated sense — e.g. a
    # jobs channel saying "slots" 333 times, or a fintech article mentioning "gambling" once.
    # Frequency is therefore useless as a discriminator; the number of DISTINCT anchors is not.
    anchors_msg = [k for k in _match_keywords(GAMBLING_ANCHORS, combined_messages, norm_messages)
                   if k not in anchors_meta]
    msg_anchor_recurring = 0
    if anchors_msg:
        recurring = [k for k in anchors_msg
                     if len(re.findall(rf"(?<!\w){re.escape(k.lower())}(?!\w)", combined_messages)) >= 2]
        n_distinct, n_recurring = len(anchors_msg), len(recurring)
        msg_anchor_recurring = n_recurring
        if n_distinct >= 5 or n_recurring >= 3:
            pts, sev = 35, "strong"
        elif n_distinct >= 3 or n_recurring >= 2:
            pts, sev = 25, "strong"
        elif n_distinct == 2:
            pts, sev = 12, "moderate"
        else:
            pts, sev = 6, "contextual"
        score += pts
        add(sev, "Gambling terms in messages",
            f"Posted messages use {n_distinct} distinct gambling/betting term(s) "
            f"({n_recurring} recurring). Breadth of vocabulary — not raw frequency — "
            "separates real gambling operations from incidental word use.",
            pts, anchors_msg)

    # ── Gambling: India-facing bookmaker brands (name/bio, messages, or domains) ─────
    # Brand names are unambiguous — nobody says "Mahadev Book" or "Reddy Anna" incidentally.
    # Scored on the gambling axis here; detect_india_targeting also reads them for geography.
    bookmaker_meta = sorted({m.group(0).strip() for m in INDIAN_BOOKMAKER_RE.finditer(combined_meta)})
    bookmaker_msgs = sorted({m.group(0).strip() for m in INDIAN_BOOKMAKER_RE.finditer(combined_messages)})
    bookmaker_domains = sorted({d for d in extracted_domains if INDIAN_BOOKMAKER_RE.search(d)})
    bookmaker_hits = sorted(set(bookmaker_meta + bookmaker_msgs + bookmaker_domains))
    if bookmaker_hits:
        # In the channel's own name/bio, or on its linked domains, this IS the operation.
        pts = 35 if (bookmaker_meta or bookmaker_domains) else 25
        score += pts
        add("strong", "India-facing bookmaker brand",
            "Names a known India-facing betting brand (e.g. Mahadev Book, Reddy Anna, Lotus365) "
            "in its title/bio, its messages, or its linked domains. These are betting operations, "
            "so the brand name is direct evidence of gambling — not merely an Indian audience.",
            pts, bookmaker_hits)

    # ── Gambling: known gambling platform domains ────────────────────────────────────
    gambling_domain_matches = [d for d in extracted_domains if any(gd in d for gd in GAMBLING_DOMAINS)]
    if gambling_domain_matches:
        score += 30
        add("strong", "Links to known gambling platforms",
            "Messages link out to domains on the known gambling-platform list.",
            30, gambling_domain_matches)

    # Structural betting notation (odds lines / crash multipliers). Format-based, so it
    # catches tipster and crash-game channels whose vocabulary the keyword lists miss.
    #
    # crash_multiplier is the exception: "2.5x" is IDENTICAL in an Aviator round and in a
    # memecoin channel bragging about a 5.0x price move, and the second is far more common.
    # On its own it was scoring Binance Wallet Announcements and dozens of token channels at
    # 55 (+30 notation, then strong_gambling_signal unlocked +15 ambiguous and +10 media).
    # Format cannot separate them — context can — so a multiplier only counts alongside an
    # actual gambling signal. Odds lines ("over 2.5", "@ 1.85") stay standalone-strong;
    # nobody writes those about a token.
    # `credible_evidence` is the same bar strong_gambling_signal uses, minus the notation term
    # (which would be circular). One stray anchor is not enough: a memecoin channel saying
    # "plinko" once would otherwise corroborate its own price multipliers.
    credible_evidence = bool(
        anchors_meta or gambling_domain_matches or bookmaker_hits
        or len(anchors_msg) >= 3 or msg_anchor_recurring >= 2
    )
    notation_hits = {name: len(rx.findall(full_text)) for name, rx in BETTING_NOTATION.items()}
    crash_only = {k: v for k, v in notation_hits.items() if k == "crash_multiplier"}
    bookmaker_notation = {k: v for k, v in notation_hits.items() if k != "crash_multiplier"}
    crash_corroborated = credible_evidence or sum(bookmaker_notation.values()) >= 5
    counted = dict(bookmaker_notation)
    if crash_corroborated:
        counted.update(crash_only)
    notation_total = sum(counted.values())
    notation_kinds = [k for k, v in counted.items() if v]
    if notation_total >= 5:
        pts = 30 if notation_total >= 20 else 20
        score += pts
        add("strong", "Bookmaker odds / crash-game notation",
            f"Messages quote betting lines or crash multipliers "
            f"({', '.join(f'{k}×{counted[k]}' for k in notation_kinds)}) — a structural "
            "signal of a betting/tipster operation independent of wording.",
            pts, notation_kinds)
    elif crash_only.get("crash_multiplier", 0) >= 5 and not crash_corroborated:
        add("contextual", "Multiplier notation without gambling context",
            f"Found {crash_only['crash_multiplier']} 'N.Nx' multipliers, but no gambling term, "
            "brand or domain to corroborate them. In crypto channels this is price-move "
            "shorthand ('5.0x'), not crash-game results, so it does not raise gambling risk.",
            0, ["crash_multiplier"])

    all_anchors = anchors_meta + anchors_msg + bookmaker_hits
    # `has_gambling_anchor = bool(all_anchors or gambling_domain_matches or notation_total >= 5)`
    # stood here and was computed and discarded. It was the looser gate this next line
    # replaced; keeping it around invited someone to reach for the wrong one.
    #
    # A *credible* gambling signal — gates the corroborating bonuses below. One stray anchor
    # is not enough: otherwise a jobs channel saying "slots", or an article mentioning
    # "gambling" once, collects the ambiguous-terms and media bonuses and drifts into Medium.
    strong_gambling_signal = credible_evidence or notation_total >= 5

    # ── Ambiguous terms: corroborate ONLY when a real gambling anchor is present ──────
    ambiguous_hits = _match_keywords(AMBIGUOUS_TERMS, full_text, norm_full)
    if ambiguous_hits:
        if strong_gambling_signal:
            score += 15
            add("moderate", "Betting / financial terms alongside gambling signals",
                "Wagering/deposit/bonus-style terms appear together with explicit gambling signals.",
                15, ambiguous_hits)
        else:
            add("contextual", "Ambiguous betting/financial terms (no gambling anchor)",
                "Terms like bet/stake/deposit/bonus are present but WITHOUT any explicit gambling "
                "term — common in crypto/trading channels, so they do not raise gambling risk.",
                0, ambiguous_hits)

    # ── Crypto axis (orthogonal — never feeds gambling risk) ─────────────────────────
    crypto_kw = _match_keywords(CRYPTO_KEYWORDS, full_text, norm_full)
    crypto_kw_meta = _match_keywords(CRYPTO_KEYWORDS, combined_meta, norm_meta)
    crypto_domain_matches = [d for d in extracted_domains if any(cd in d for cd in CRYPTO_DOMAINS)]
    if crypto_kw:
        crypto_score += 20 if crypto_kw_meta else 15
    if crypto_domain_matches:
        crypto_score += 25
    if crypto_kw or crypto_domain_matches:
        add("info", "Crypto / token-trading indicators (not gambling)",
            "Crypto-trading vocabulary and/or DEX/explorer domains are present. Recorded for "
            "context; these do not count toward gambling risk.",
            0, sorted(set(crypto_kw + crypto_domain_matches)))

    # ── Media ratio: only meaningful once a gambling anchor exists ───────────────────
    if media_count > 0 and strong_gambling_signal:
        media_ratio = media_count / max(1, len(message_texts))
        if media_ratio > 0.3:
            score += 10
            add("contextual", "High media ratio",
                f"A high share of posts carry media ({media_count} posts with media).",
                10)

    # ── India-targeting axis (labelling only — does NOT gate crawl expansion) ────────
    targets_india, india_signals = detect_india_targeting(f"{combined_meta} {combined_messages}")
    if targets_india:
        add("info", "Targets an Indian audience",
            "Signals indicate this channel addresses Indian users (script, UPI/INR payment "
            "rails, Indian betting vocabulary or bookmakers, or Hinglish).",
            0, india_signals)

    if len(message_texts) == 0:
        add("info", "No message evidence",
            "No messages have been collected for this channel yet, so scoring is metadata-only.",
            0)

    # ── Was there actually anything to read? ────────────────────────────────────────
    # A low score means "no evidence found", which is NOT the same as "no evidence exists".
    # These operators post rate cards, payment QRs and screenshots as IMAGES with no caption
    # (Reddy Anna: 270/300 messages carry zero text; Mahadev Book: 289/300), so the scorer
    # sees an almost empty corpus and returns ~0. Reporting that as "Low Risk / Clean" is a
    # false all-clear — the worst failure mode here — so an unreadable channel is labelled
    # UNASSESSED instead. Album siblings count as text-less too (Telegram puts the caption on
    # only one message of a grouped post), which is why the threshold is deliberately low.
    n_with_text = sum(1 for t in message_texts if (t or "").strip())
    text_coverage = n_with_text / len(message_texts) if message_texts else 0.0
    media_only = (len(message_texts) >= 20 and text_coverage < 0.25)
    if media_only:
        add("info", "Mostly images — little text to analyse",
            f"Only {n_with_text} of {len(message_texts)} collected messages contain any text "
            f"({text_coverage:.0%}); the rest are images with no caption. Scoring is based on "
            "the little text available, so a low score here means UNREAD, not clean. Needs OCR.",
            0)

    risk_score = min(100, score)

    # Gray-band: a Medium score driven by a SINGLE stray gambling anchor amid a strong crypto
    # signal (and no gambling domain) is almost always a memecoin named "jackpot"/"roulette" or
    # a crypto-trading channel — not a gambling operation. Treat it as crypto so it neither
    # inflates the gambling set nor seeds crawl expansion (the discovery frontier gate keys off
    # this label). Multi-anchor or gambling-domain channels are unaffected — those stay gambling.
    # A named bookmaker brand is conclusive and never demoted to crypto, however crypto-heavy
    # the channel reads — the India-facing operators all advertise USDT deposits.
    gray_band_crypto = (crypto_score >= 25 and len(all_anchors) <= 1
                        and not gambling_domain_matches and not bookmaker_hits)

    # ── Classification ───────────────────────────────────────────────────────────────
    # Gambling wins whenever it scores strongly (crypto-casinos are still gambling); a channel
    # is "Crypto (non-gambling)" when gambling risk is low, OR it's a gray-band crypto channel.
    if risk_score >= 60:
        classifier_result = "High Risk (Gambling)"
    elif risk_score >= 30 and not gray_band_crypto:
        classifier_result = "Medium Risk"
    elif len(message_texts) == 0 and risk_score < 30:
        classifier_result = "Unclassified (0 Messages)"
    elif media_only:
        # Scored too low to call, on a corpus we could barely read — say so rather than
        # implying the channel was checked and found clean.
        classifier_result = "Unassessed (Media-Only)"
    elif crypto_score >= 25:
        classifier_result = "Crypto (non-gambling)"
    else:
        classifier_result = "Low Risk / Clean"
        if not any(r["severity"] != "info" for r in reasons):
            add("info", "No suspicious indicators",
                "No gambling, promotional or financial indicators were found.", 0)

    india = {"targets_india": targets_india, "signals": india_signals}
    return language, risk_score, classifier_result, reasons, india

if __name__ == "__main__":
    # Test cases
    sample = """
    Hello! Visit our casino at https://www.bettingmaster.com/play or mega-bets.ru.
    Contact us at admin@bettingmaster.com or call +919876543210.
    Send deposits to:
    BTC: 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
    USDT (TRC20): TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t
    ETH: 0x71C7656EC7ab88b098defB751B7401B5f6d8976F
    """
    print("Extracting from sample...")
    res = extract_entities(sample)
    import json
    print(json.dumps(res, indent=2))
