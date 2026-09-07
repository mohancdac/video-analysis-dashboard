"""Phone extraction. Plain function calls, no database.

Almost every case here is a string observed in the live corpus. The false-positive tests
matter more than the rest: a wrong number in an evidence export gets acted on, and the rule
this module replaced produced 47 numbers of which one was Indian.
"""

from crawler.domain.extraction import phones as P


# ------------------------------------------------------------------ what the old rule missed
def test_human_formatting_no_longer_defeats_the_match():
    """The rule this replaced required the `+` glued to contiguous digits, so every one of
    these — all real spellings from the corpus — extracted nothing."""
    for text, expected in (
        ("+919352108965", "+919352108965"),
        ("call +91 93521 08965 now", "+919352108965"),
        ("+91-93521-08965", "+919352108965"),
        ("WhatsApp info : +1(587)287-4144", "+15872874144"),
        ("por WhatsApp para o numero +55 48 99158-9117", "+5548991589117"),
    ):
        hits = P.extract(text)
        assert [h.e164 for h in hits] == [expected], f"{text!r} -> {[h.e164 for h in hits]}"


# ------------------------------------------------------------------ whatsapp links
def test_every_click_to_chat_form_yields_the_subscriber_number():
    for url in (
        "https://wa.me/919352108965",
        "https://wa.me/+919352108965",
        "https://api.whatsapp.com/send?phone=919352108965",
        "https://web.whatsapp.com/send?phone=+919352108965&text=hi",
        "whatsapp://send?phone=919352108965",
    ):
        hits = P.extract(url)
        assert [h.e164 for h in hits] == ["+919352108965"], url
        assert hits[0].source == P.WHATSAPP_LINK


def test_a_link_with_no_subscriber_number_invents_none():
    """A group invite, a broadcast channel and a short link have no number behind them. The
    short links resolve to one only over the network, which this module does not do."""
    for url in (
        "https://chat.whatsapp.com/EUvradjRfGK5EuKBhJ37hE",
        "https://whatsapp.com/channel/0029Vb6fTx6F1YlOI0BWmp0i",
        "https://wa.me/message/QK5ABCDEFGHIJ1",
        "https://wa.me/qr/64SWL44AHZRKA1",
        "https://wa.link/mahadevnewids",
    ):
        assert P.extract(url) == (), url


def test_a_number_hidden_in_a_link_target_is_found():
    """`+15798177049` sits in a `textUrl` href in three channels and in none of their message
    bodies. Scanning only visible text misses it everywhere it appears."""
    hits = P.from_links(["https://wa.me/15798177049"])
    assert [h.e164 for h in hits] == ["+15798177049"]
    assert hits[0].source == P.WHATSAPP_LINK

    hits = P.extract("Click here", link_urls=["https://wa.me/15798177049"])
    assert [h.e164 for h in hits] == ["+15798177049"]


# ------------------------------------------------------------------ telegram's own entities
def test_telegram_phone_entities_are_read():
    text = "WhatsApp: +1(587)287-4144"
    entities = [{"_": "MessageEntityPhone", "offset": 10, "length": 15}]
    hits = P.from_telegram_entities(text, entities)
    assert [h.e164 for h in hits] == ["+15872874144"]
    assert hits[0].source == P.TELEGRAM_ENTITY


def test_entity_offsets_are_utf16_not_characters():
    """Telegram counts UTF-16 code units. These channels are saturated with emoji, each a
    surrogate pair, so character-index slicing lands short on almost every real message."""
    text = "🎰🎲 call +919352108965"
    offset = len("🎰🎲 call ".encode("utf-16-le")) // 2
    span = P.utf16_slice(text, offset, 13)
    assert span == "+919352108965"
    assert P.utf16_slice(text, 0, 2) == "🎰"


def test_junk_telegram_marks_as_a_phone_is_still_rejected():
    """Both are real `MessageEntityPhone` spans in the corpus. Telegram's detector is the
    broadest source available and is not authoritative."""
    for junk in ("1000000000", "123456789"):
        entities = [{"_": "MessageEntityPhone", "offset": 0, "length": len(junk)}]
        assert P.from_telegram_entities(junk, entities) == (), junk


def test_non_phone_entities_are_ignored():
    text = "https://yesspin1.com"
    entities = [{"_": "MessageEntityUrl", "offset": 0, "length": 20}]
    assert P.from_telegram_entities(text, entities) == ()


# ------------------------------------------------------------------ the false positives
def test_a_telegram_user_id_is_not_a_mobile():
    """A Telegram user ID is ten digits starting 6-9, exactly like an Indian mobile. This is
    a moderation bot's output, not a contact — and it is the single largest false-positive
    family in the corpus."""
    assert P.extract("User RDX FF LIVE's ID is 6290766183.") == ()
    assert P.extract("Wine Chit [8412159069] used a banned word.") == ()
    assert P.extract("https://t.me/Itzdhruvrichstar_bot?start=6675265376") == ()


def test_an_ethereum_address_does_not_contain_a_phone():
    """`0xF1583B921f11F73E45927529d5DbDF9148867777` ends in `9148867777`. A numeric boundary
    lets this through because the preceding character is a hex *letter*."""
    for text in (
        "📄 0xF1583B921f11F73E45927529d5DbDF9148867777 🔎 Call KOL",
        "0x415E65BD1C67154CD47a96257CBC917896264444 phone",
        "contact 0xb8c761c0f2bf9928732891b5e72eac6279fd4941",
    ):
        assert P.extract(text) == (), text


def test_a_decimal_is_not_glued_into_a_number():
    """Allowing `.` as a separator turned this into `8012199187`."""
    assert P.extract("Spent $19,080.12 (199.187 SOL) call me") == ()


def test_an_app_store_id_is_not_a_mobile():
    text = "https://apps.apple.com/br/app/clube-quali/id6741807667 no seu celular"
    assert P.extract(text) == ()


def test_a_price_range_is_two_numbers_not_a_mobile():
    """Telegram marks these `MessageEntityPhone` itself. Stripping the hyphen from a crypto
    price range yields a well-formed Indian mobile — nine of the first twenty-three +91
    numbers found were ranges like these, all from trading channels."""
    for span in ("79030-79300", "85100-85550", "63600-64000", "92500-94500"):
        assert P.is_numeric_range(span), span
        entities = [{"_": "MessageEntityPhone", "offset": 0, "length": len(span)}]
        assert P.from_telegram_entities(span, entities) == (), span
    assert P.extract("$BTC It now shows 79030-79300 then 75684.") == ()


def test_the_range_guard_does_not_eat_a_hyphenated_phone():
    """A real number split across a hyphen fails the range test on ordering or on distance,
    so the guard costs no recall on the formats people actually write."""
    assert not P.is_numeric_range("98765-43210")       # descending
    assert not P.is_numeric_range("61234-98765")       # ascending but nowhere near
    assert not P.is_numeric_range("287-4144")          # unequal lengths
    assert P.normalize("+91 98765-43210") == "+919876543210"
    assert P.normalize("+1(587)287-4144") == "+15872874144"
    assert P.normalize("+55 48 99158-9117") == "+5548991589117"


# ------------------------------------------------------------------ the contextual rule
def test_a_bare_mobile_needs_a_contact_word():
    assert [h.e164 for h in P.extract("My whatsapp number 8107848822")] == ["+918107848822"]
    assert [h.e164 for h in P.extract("संपर्क करें 9876543210")] == ["+919876543210"]
    # Same digits, no contact word: an identifier as far as we can tell.
    assert P.extract("Winner 8107848822 claimed the prize") == ()


def test_the_contextual_source_is_recorded_as_such():
    """An analyst must be able to tell an inference from a certainty."""
    hit = P.extract("My whatsapp number 8107848822")[0]
    assert hit.source == P.CONTEXTUAL
    assert P.extract("https://wa.me/918107848822")[0].source == P.WHATSAPP_LINK


# ------------------------------------------------------------------ normalization
def test_a_country_code_is_never_invented():
    """Ten digits starting 6-9 is an Indian mobile *or* a Telegram user ID *or* a trade size.
    Assuming India by default stamped `+91` onto numbers from Russian channels and a USDT
    trade bot — inventing evidence, which is worse than extracting nothing."""
    assert P.normalize("9876543210") == ""
    assert P.normalize("9876543210", assume_india=True) == "+919876543210"


def test_a_written_country_code_is_honoured_without_assuming():
    assert P.normalize("+91 98765 43210") == "+919876543210"
    assert P.normalize("0091 98765 43210") == "+919876543210"


def test_implausible_numbers_normalize_to_nothing():
    for junk in ("", None, "12345", "0000000000", "123456789", "9876543210987654321"):
        assert P.normalize(junk) == "", junk


def test_a_fragment_anonymous_number_survives():
    """`+888…` looks synthetic and is a real Telegram anonymous number bought on Fragment.
    An operator paying for one is signal, so low digit variety must not be a rejection."""
    assert P.normalize("+88808888888") == "+88808888888"
    assert P.is_plausible("88800888888")


def test_digits_matches_the_selector_normalization():
    """`selectors.normalize(PHONE, …)` stores digits without the `+`; the two must agree or a
    lookup misses its own stored row."""
    from crawler.domain.policy import selectors as S
    hit = P.extract("https://wa.me/919352108965")[0]
    assert hit.digits == S.normalize(S.PHONE, hit.e164)


# ------------------------------------------------------------------ dedupe
def test_one_number_found_twice_keeps_the_stronger_source():
    text = "WhatsApp me on +919352108965 or https://wa.me/919352108965"
    hits = P.extract(text)
    assert [h.e164 for h in hits] == ["+919352108965"]
    assert hits[0].source == P.WHATSAPP_LINK


def test_empty_input_is_empty_output_not_an_error():
    assert P.extract("") == ()
    assert P.extract(None) == ()
    assert P.from_links(None) == ()
    assert P.from_telegram_entities("x", None) == ()
