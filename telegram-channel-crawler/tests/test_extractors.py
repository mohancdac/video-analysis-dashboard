"""Reference discovery and identifier classification.

Moved here from worker.py, where these were pure functions sitting in a module that also
does Telethon I/O — so exercising them meant importing worker.py, and nothing tested them
directly. They are unchanged in behaviour; only their location moved, alongside the
Telegram reference patterns (TME_LINK_RE and friends) they are built from.
"""

import pytest

from crawler.domain.extraction.extractors import (
    INDIAN_BOOKMAKER_RE,
    extract_refs,
    is_bot_username,
    is_reserved_mention,
    structural_is_invite,
)


# --------------------------------------------------------------------- is_bot_username
def test_a_username_ending_in_bot_is_a_bot():
    assert is_bot_username("SomeCasinoBot")


def test_a_username_not_ending_in_bot_is_not_a_bot():
    assert not is_bot_username("SomeCasinoChannel")


def test_a_blank_name_is_not_a_bot():
    assert not is_bot_username("")
    assert not is_bot_username(None)


# ----------------------------------------------------------------- is_reserved_mention
def test_group_wide_mentions_are_reserved():
    assert is_reserved_mention("everyone")
    assert is_reserved_mention("Admin")  # case-insensitive


def test_telegram_system_paths_are_reserved():
    assert is_reserved_mention("joinchat")
    assert is_reserved_mention("addstickers")


def test_an_ordinary_handle_is_not_reserved():
    assert not is_reserved_mention("some_gambling_channel")


# ----------------------------------------------------------------- structural_is_invite
def test_an_invite_link_is_structurally_an_invite():
    assert structural_is_invite("t.me/+AbCdEf12345")


def test_an_at_prefixed_name_is_never_an_invite():
    assert not structural_is_invite("@some_channel")


def test_a_hyphen_makes_an_identifier_structurally_an_invite():
    """'-' is illegal in usernames, so anything containing one can't be a public handle."""
    assert structural_is_invite("abc-def")


def test_a_legal_username_shape_is_not_an_invite():
    assert not structural_is_invite("some_gambling_channel")


def test_a_username_shaped_invite_hash_fools_the_structural_guess():
    """The bug that killed a real analyst request: a 16-character invite hash beginning with
    a letter satisfies the username grammar too, so this guess wrongly reads it as a
    username. That is exactly why `worker.resolve_is_invite` trusts the recorded observation
    type first and only falls back to this guess when the identifier was never observed."""
    assert not structural_is_invite("IuLh62A9WFJkNzJl")


def test_a_blank_identifier_is_not_an_invite():
    assert not structural_is_invite("")
    assert not structural_is_invite(None)


# ------------------------------------------------------------------------- extract_refs
def test_extract_refs_finds_a_tme_link():
    assert ("PUBLIC_USERNAME", "somechannel", "link") in extract_refs(
        "join us at t.me/somechannel")


def test_extract_refs_finds_a_mention():
    assert ("PUBLIC_USERNAME", "somechannel", "mention") in extract_refs(
        "cross-posted from @somechannel")


def test_extract_refs_finds_an_invite():
    assert ("PRIVATE_INVITE", "AbCdEf12345", "invite") in extract_refs(
        "private group: t.me/+AbCdEf12345")


def test_extract_refs_finds_a_whatsapp_number():
    assert ("WHATSAPP_LINK", "wa.me/919876543210", "whatsapp") in extract_refs(
        "contact us on wa.me/919876543210")


def test_extract_refs_skips_reserved_mentions():
    """A bare @everyone or a t.me/joinchat system path is never a crawlable channel."""
    refs = extract_refs("attention @everyone, see t.me/joinchat/something")
    assert not any(r[1] == "everyone" for r in refs)


def test_extract_refs_is_empty_for_blank_text():
    assert extract_refs("") == []
    assert extract_refs(None) == []


def test_extract_refs_deduplicates_and_sorts():
    refs = extract_refs("t.me/samechannel and @samechannel and t.me/samechannel again")
    assert refs == sorted(set(refs))


# ------------------------------------------------------- INDIAN_BOOKMAKER_RE
# A root that is also an ordinary Hindi word only counts with a betting qualifier. Mahadev is
# Shiva, Radhe is Krishna-adjacent and Murliwala is Krishna the flute-bearer, so a bare match
# would score devotional channels as betting syndicates. The brand forms are the whole signal:
# without them "Murliwala Book" — 500 messages of cricket bet slips for murliwala365.com —
# scored 0 and was labelled "Low Risk / Clean", the same failure MAHADEV BOOK produced.
@pytest.mark.parametrize("text, expected", [
    ("Murliwala Book 🦚", "Murliwala Book"),
    ("murliwalabook", "murliwalabook"),
    ("Only Available On Murliwala365.com", "Murliwala365"),
    ("mahadev book", "mahadev book"),
    ("radhe exch", "radhe exch"),
    ("lotus365", "lotus365"),
])
def test_a_bookmaker_brand_is_matched(text, expected):
    match = INDIAN_BOOKMAKER_RE.search(text)
    assert match and match.group(0) == expected


@pytest.mark.parametrize("text", [
    "murliwala ji ki jai",
    "Murliwala Krishna bhajan",
    "radhe radhe",
    "mahadev ke bhakt",
    "fair play was shown by both teams",
])
def test_the_bare_root_alone_is_not_a_bookmaker(text):
    assert INDIAN_BOOKMAKER_RE.search(text) is None
