"""Finding phone numbers in a Telegram message, and saying where each one came from.

Split out of `extractors.py` because the old rule was one line and wrong in a way that took
the whole phone side of the index down with it:

    re.finditer(r"(?:\\+)[1-9]\\d{7,14}\\b", text)

The `+` had to be glued to contiguous digits, so every number a human actually typed was
missed — `+91 93521 08965`, `+91-98765-43210`, `+1(587)287-4144`. Measured against the live
corpus that rule found 47 numbers, **one** of them Indian, in a project whose subject is
India-facing gambling. The union of the rules below finds 541 across 70 channels.

## Precision is the whole problem

A phone number in an evidence export gets acted on, so a false one is worse than a missing
one. Everything here was measured against the stored corpus, and each rule below exists
because a looser version of it produced garbage:

* **A Telegram user ID is ten digits starting 6-9** — identical in shape to an Indian mobile.
  `[6290766183] used a banned word` is a moderation bot, not a contact. This is why a bare
  ten-digit number is only accepted with a contact word beside it.
* **Ethereum addresses contain phone-shaped digit runs.**
  `0xF1583B921f11F73E45927529d5DbDF9148867777` yields `9148867777`. A numeric boundary is not
  enough — the character before the match may be a hex *letter*, so boundaries are
  alphanumeric.
* **A `.` separator merges decimals.** Allowing it turned `$19,080.12 (199.187 SOL)` into
  `8012199187`. Separators are space, hyphen and parentheses only.
* **Telegram's own detector emits junk** — `+1000000000` and `+123456789` are both marked
  `MessageEntityPhone` in this corpus. Its output is filtered like any other rule's.

## Sources are recorded, not collapsed

Each hit carries the rule that found it. A number from a `wa.me` link *is* a WhatsApp contact
by construction; a bare number sitting near the word "contact" is an inference. Storing both
without the distinction would leave an analyst unable to tell which is which, so `source`
rides along to the database and the export. `SOURCE_CONFIDENCE` orders them for the case
where one number is found several ways.

Stdlib only, like every module under `domain/`.
"""

import re
from dataclasses import dataclass

# --------------------------------------------------------------------------- sources
#: Straight out of a click-to-chat link. The number is the contact; nothing is inferred.
WHATSAPP_LINK = "whatsapp_link"
#: Telegram marked the span itself (`MessageEntityPhone`). Broad recall, some junk.
TELEGRAM_ENTITY = "telegram_entity"
#: Written in explicit international form with a leading `+`.
INTERNATIONAL = "international"
#: An Indian mobile with an explicit `91` country code but no `+`.
INDIA_CC = "india_cc"
#: A bare ten-digit Indian mobile, accepted only because a contact word sits beside it.
CONTEXTUAL = "contextual"

#: Most trustworthy first. Used to pick a winner when one number is found several ways.
SOURCE_CONFIDENCE = (WHATSAPP_LINK, INTERNATIONAL, INDIA_CC, TELEGRAM_ENTITY, CONTEXTUAL)

_RANK = {s: i for i, s in enumerate(SOURCE_CONFIDENCE)}

# --------------------------------------------------------------------------- patterns
#: What a human types inside a number. Deliberately excludes `.` — see the module docstring.
_SEP = r"[ \-()]{0,3}"

#: Alphanumeric, not numeric: the character before a match may be a hex letter.
_NOT_BEFORE = r"(?<![0-9A-Za-z+@\[])"
_NOT_AFTER = r"(?![0-9A-Za-z\]@])"

#: Every WhatsApp click-to-chat form that carries a subscriber number. Deliberately excludes
#: `wa.me/message/<code>`, `wa.me/qr/<code>`, `chat.whatsapp.com/<invite>` and
#: `whatsapp.com/channel/<id>`: the first two are short links that only resolve to a number
#: over the network, and the last two are a group and a broadcast channel, which have no
#: subscriber number at all. Matching them would invent numbers out of invite codes.
WHATSAPP_LINK_RE = re.compile(
    r"(?:wa\.me"
    r"|(?:api\.|web\.|chat\.)?whatsapp\.com/send"
    r"|whatsapp://send)"
    r"(?:/|/?\?[^\s]{0,120}?phone=)"
    r"\+?(\d{8,15})(?!\d)",
    re.IGNORECASE,
)

#: Explicit international form. The `+` is what makes this safe without context.
INTERNATIONAL_RE = re.compile(
    rf"(?<![0-9A-Za-z])\+{_SEP}([1-9](?:{_SEP}\d){{7,14}}){_NOT_AFTER}"
)

#: An Indian mobile carrying its country code without a `+`.
INDIA_CC_RE = re.compile(
    rf"{_NOT_BEFORE}(?:0091|91){_SEP}([6-9](?:{_SEP}\d){{9}}){_NOT_AFTER}"
)

#: A bare Indian mobile: leading 6-9 then nine digits. Shape alone proves nothing — see
#: `CONTACT_WORD_RE`, without which this matches every Telegram user ID in the corpus.
INDIA_BARE_RE = re.compile(rf"{_NOT_BEFORE}([6-9]\d{{9}}){_NOT_AFTER}")

#: A word that makes a bare number a contact rather than an identifier. Hindi included: these
#: channels write "व्हाट्सएप" and "संपर्क" as often as the English.
CONTACT_WORD_RE = re.compile(
    r"whats?\s?app|watsapp|wtsapp|wtsp|व्हाट्सएप|वॉट्सऐप|\bwa\b"
    r"|contact|संपर्क|call\b|कॉल|mobile|मोबाइल|\bph\b|phone|फोन"
    r"|\bnum(?:ber)?\b|\bno\.?\b|dm\b|sms",
    re.IGNORECASE,
)

#: A word that means the neighbouring ten-digit number is an identifier, not a contact. Each
#: of these was observed producing a false positive.
NOT_A_CONTACT_RE = re.compile(
    r"\bid\b|\buser\b|\?start=|banned word|\bsol\b|\busdt\b|\btxn?\b"
    r"|order|invoice|\butr\b|0x[0-9a-f]{6}",
    re.IGNORECASE,
)

#: How far either side of a bare number to look for a contact word.
CONTEXT_WINDOW = 40

_NON_DIGIT_RE = re.compile(r"\D")


@dataclass(frozen=True)
class PhoneHit:
    """One number, in E.164, with the rule that found it and the text it came from.

    `evidence` is the raw span as written. Kept because an analyst reviewing a borderline hit
    needs to see `+91 98765 43210` rather than the normalized digits — and because a truncated
    match is only recognisable from the original.
    """

    e164: str
    source: str
    evidence: str = ""

    @property
    def digits(self):
        """Country-coded digits with no `+`, matching `selectors.normalize(PHONE, …)`."""
        return self.e164.lstrip("+")


def utf16_slice(text, offset, length):
    """The substring a Telegram entity points at.

    Entity offsets are **UTF-16 code units**, not characters. These channels are saturated
    with emoji, every one of which is a surrogate pair, so slicing by character index lands
    in the wrong place on almost every message that has an entity worth reading.
    """
    if not text or length <= 0 or offset < 0:
        return ""
    encoded = text.encode("utf-16-le")
    return encoded[offset * 2:(offset + length) * 2].decode("utf-16-le", "ignore")


def is_numeric_range(raw):
    """Whether `raw` is a span like `79030-79300` — two numbers, not one.

    Crypto channels quote price levels constantly (`$BTC ... shows 79030-79300 then 75684`,
    `Longed here 82500 (85100-85550)`), Telegram marks those spans `MessageEntityPhone`, and
    stripping the hyphen turns them into a perfectly well-formed Indian mobile. Nine of the
    first twenty-three +91 numbers this module found were price ranges.

    The discriminator is that a range's two halves are the *same magnitude* and ascending:
    both sides equal length, second larger than the first, and within 10% of it. A real
    number split `98765-43210` fails on the ordering, and one split `61234-98765` fails on
    the distance, so neither is touched.
    """
    parts = (raw or "").split("-")
    if len(parts) != 2:
        return False
    left, right = (_NON_DIGIT_RE.sub("", p) for p in parts)
    if not left or not right or len(left) != len(right) or len(left) < 4:
        return False
    low, high = int(left), int(right)
    return 0 < high - low < low / 10


def normalize(raw, *, assume_india=False):
    """`raw` as `+<country><subscriber>`, or "" if it cannot be one.

    **`assume_india` must be earned.** A bare ten-digit number starting 6-9 is an Indian
    mobile *or* a Telegram user ID *or* a trade size *or* a ten-digit number in a Russian
    channel — the shape alone says nothing. Only a caller holding independent evidence of a
    contact (a nearby contact word, an explicit `91` prefix) may pass this.

    Defaulting it on was a real bug, not a hypothetical: it stamped `+91` onto numbers from
    `Банки, деньги, два офшора` and a USDT trade bot, producing Indian mobile numbers for
    channels that had never mentioned one. Fabricating a country code in an evidence export
    is worse than extracting nothing.
    """
    if is_numeric_range(raw):
        return ""
    digits = _NON_DIGIT_RE.sub("", raw or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if assume_india and len(digits) == 10 and digits[0] in "6789":
        digits = "91" + digits
    return "+" + digits if is_plausible(digits) else ""


def is_plausible(digits):
    """Whether these digits could be a real subscriber number.

    Rejects what the looser rules and Telegram's own detector actually produced, not a
    hypothetical worst case: sequences (`123456789`), a single repeated digit, a leading zero
    after normalization, and anything outside E.164's 8-15.

    Deliberately does **not** reject low-digit-variety numbers. `+888 0888 8888` looks
    synthetic and is a real Telegram anonymous number bought through Fragment — an operator
    paying for one is signal, not noise.
    """
    if not digits or not digits.isdigit():
        return False
    if not 8 <= len(digits) <= 15:
        return False
    if digits[0] == "0":
        return False
    if len(set(digits)) == 1:
        return False
    if _is_run(digits):
        return False
    # Country code 1 is the North American Numbering Plan, which is fixed-length: 1 + a
    # 3-digit area code + a 7-digit subscriber number, and neither the area code nor the
    # exchange may begin 0 or 1. Checking the plan rather than the symptom is what rejects
    # `+1000000000`, which Telegram itself marks as a phone in four channels.
    if digits[0] == "1":
        if len(digits) != 11 or digits[1] in "01" or digits[4] in "01":
            return False
    return True


def _is_run(digits):
    """Whether the digits ascend or descend by one throughout — `123456789`, `987654321`."""
    if len(digits) < 4:
        return False
    steps = {int(b) - int(a) for a, b in zip(digits, digits[1:])}
    return steps in ({1}, {-1})


def from_links(urls):
    """Hits for every WhatsApp click-to-chat link in `urls`.

    Separate from `extract` because the URLs worth searching are frequently **not in the
    visible text**: a `textUrl` entity or an inline button shows "Click here" and hides
    `wa.me/…` in its target. Measured, that is not theoretical — `+15798177049` appears in
    three channels and in none of their message bodies.
    """
    hits = []
    for url in urls or ():
        for match in WHATSAPP_LINK_RE.finditer(url or ""):
            number = normalize(match.group(1))
            if number:
                hits.append(PhoneHit(number, WHATSAPP_LINK, match.group(0)))
    return _dedupe(hits)


def from_telegram_entities(text, entities):
    """Hits for every `MessageEntityPhone` Telegram marked in `text`.

    Telegram's detector is the broadest source available and costs nothing — the spans are
    already in the stored message JSON. It is also the least precise, which is why its output
    goes through `is_plausible` like everything else and is recorded as its own source.
    """
    hits = []
    for entity in entities or ():
        if not isinstance(entity, dict):
            continue
        if entity.get("_") != "MessageEntityPhone":
            continue
        span = utf16_slice(text or "", entity.get("offset") or 0, entity.get("length") or 0)
        # Telegram marks numbers in *local* format too, and the span carries no country. A
        # bare "7704458262" in a Russian tech channel is not an Indian mobile, so without a
        # leading `+` there is nothing here to build an E.164 number from. Such a span is
        # left to the contextual rule, which only accepts it beside a contact word.
        if "+" not in span:
            continue
        number = normalize(span)
        if number:
            hits.append(PhoneHit(number, TELEGRAM_ENTITY, span))
    return _dedupe(hits)


def extract(text, *, entities=(), link_urls=()):
    """Every phone number in a message, most trustworthy source winning per number.

    `entities` is the raw entity list from the stored message JSON; `link_urls` are the link
    targets that do not appear in the body (button URLs, `textUrl` hrefs). Both are optional
    so the function stays usable over plain text — the backfill has them, a bare caller
    may not.
    """
    text = text or ""
    hits = []
    hits.extend(from_links(link_urls))
    hits.extend(from_telegram_entities(text, entities))

    for match in WHATSAPP_LINK_RE.finditer(text):
        number = normalize(match.group(1))
        if number:
            hits.append(PhoneHit(number, WHATSAPP_LINK, match.group(0)))

    for match in INTERNATIONAL_RE.finditer(text):
        number = normalize(match.group(1))
        if number:
            hits.append(PhoneHit(number, INTERNATIONAL, match.group(0).strip()))

    # The country code is written out, so India is stated rather than assumed — the regex
    # just captures the subscriber part, which this puts back.
    for match in INDIA_CC_RE.finditer(text):
        number = normalize(match.group(1), assume_india=True)
        if number:
            hits.append(PhoneHit(number, INDIA_CC, match.group(0).strip()))

    # A contact word beside the digits is the evidence that earns the India assumption.
    for match in INDIA_BARE_RE.finditer(text):
        lo = max(0, match.start() - CONTEXT_WINDOW)
        around = text[lo:match.end() + CONTEXT_WINDOW]
        if not CONTACT_WORD_RE.search(around) or NOT_A_CONTACT_RE.search(around):
            continue
        number = normalize(match.group(1), assume_india=True)
        if number:
            hits.append(PhoneHit(number, CONTEXTUAL, match.group(0)))

    return _dedupe(hits)


def _dedupe(hits):
    """One hit per number, keeping the most trustworthy source that found it."""
    best = {}
    for hit in hits:
        current = best.get(hit.e164)
        if current is None or _RANK[hit.source] < _RANK[current.source]:
            best[hit.e164] = hit
    return tuple(sorted(best.values(), key=lambda h: h.e164))


__all__ = ["CONTACT_WORD_RE", "CONTEXTUAL", "CONTEXT_WINDOW", "INDIA_BARE_RE", "INDIA_CC",
           "INDIA_CC_RE", "INTERNATIONAL", "INTERNATIONAL_RE", "NOT_A_CONTACT_RE", "PhoneHit",
           "SOURCE_CONFIDENCE", "TELEGRAM_ENTITY", "WHATSAPP_LINK", "WHATSAPP_LINK_RE",
           "extract", "from_links", "from_telegram_entities", "is_numeric_range",
           "is_plausible", "normalize", "utf16_slice"]
