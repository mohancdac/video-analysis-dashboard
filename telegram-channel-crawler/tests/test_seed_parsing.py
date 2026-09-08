"""Seed parsing, including a differential check against the original implementation.

`_legacy_parse` below is the parsing half of `db_pg.add_seed_channel` transcribed verbatim.
Comparing against it is the point: this logic decides whether an identifier is resolved with
CheckChatInvite — the most ban-prone call the crawler makes, and the source of every
multi-hour flood wait in the logs. A transcription slip that turned usernames into invites
would not be visible until accounts started getting limited.
"""

import re

import pytest

from crawler.domain.extraction import seeds
from crawler.domain.extraction.seeds import (
    PRIVATE_INVITE,
    PUBLIC_USERNAME,
    parse_seed,
)

_TG_HOST_RE = r"(?:t\.me|telegram\.me|telegram\.dog)"


def _legacy_parse(seed_input):
    """The original db_pg.add_seed_channel parsing, verbatim. Returns (kind, id) or None."""
    seed = seed_input.strip().rstrip("/")
    if not seed:
        return None
    obs_type = "PUBLIC_USERNAME"
    identifier = seed.lstrip("@").lower()
    invite = re.search(_TG_HOST_RE + r"/(?:joinchat/|\+)([a-zA-Z0-9_-]+)", seed)
    public = re.search(_TG_HOST_RE + r"/([A-Za-z0-9_]{4,})", seed)
    if invite:
        obs_type, identifier = "PRIVATE_INVITE", invite.group(1)
    elif public:
        identifier = public.group(1).lower()
    elif not re.fullmatch(r"[A-Za-z0-9_]{4,}", identifier):
        return None
    return obs_type, identifier


CASES = [
    "@agnesodds1",
    "agnesodds1",
    "AgnesOdds1",
    "  @AgnesOdds1  ",
    "https://t.me/agnesodds1",
    "https://t.me/agnesodds1/",
    "t.me/agnesodds1",
    "telegram.me/agnesodds1",
    "telegram.dog/agnesodds1",
    "http://t.me/BabaOdds",
    "https://t.me/joinchat/AAAAAE0abc-DEF_123",
    "t.me/joinchat/AbCdEf",
    "https://t.me/+AbCdEf-123_x",
    "t.me/+AbCdEf",
    "https://t.me/c/1899364938",
    "MAHADEVBOOK",
    "a_b_c_d",
    "abcd",
    "  ",
    "",
    "abc",                      # 3 chars — too short
    "@ab",
    "not a username!",
    "https://example.com/foo",
    "https://t.me/",
    "t.me/ab",                  # too short for the public pattern
    "@@double",
    "user.name",
    "https://t.me/agnesodds1?start=x",
]


@pytest.mark.parametrize("seed", CASES)
def test_parsing_matches_the_original_implementation(seed):
    legacy = _legacy_parse(seed)
    if legacy is None:
        with pytest.raises(ValueError):
            parse_seed(seed)
    else:
        target = parse_seed(seed)
        assert (target.kind, target.identifier) == legacy


# ---------------------------------------------------------------- explicit behaviour
def test_a_bare_username_is_a_public_username():
    target = parse_seed("@AgnesOdds1")
    assert target.kind == PUBLIC_USERNAME
    assert target.identifier == "agnesodds1"
    assert not target.is_invite


def test_usernames_are_lowercased():
    """Telegram treats them case-insensitively and the observation tables key on them."""
    assert parse_seed("MAHADEVBOOK").identifier == "mahadevbook"
    assert parse_seed("https://t.me/BabaOdds").identifier == "babaodds"


def test_invite_hashes_keep_their_case():
    """An invite hash is an opaque case-sensitive token; folding it resolves to nothing."""
    target = parse_seed("https://t.me/joinchat/AbCdEf-123_x")
    assert target.kind == PRIVATE_INVITE
    assert target.identifier == "AbCdEf-123_x"
    assert target.is_invite


def test_the_plus_form_is_also_an_invite():
    assert parse_seed("https://t.me/+AbCdEf").kind == PRIVATE_INVITE


@pytest.mark.parametrize("host", ["t.me", "telegram.me", "telegram.dog"])
def test_all_three_telegram_hosts_are_accepted(host):
    assert parse_seed(f"https://{host}/agnesodds1").identifier == "agnesodds1"


def test_a_trailing_slash_is_ignored():
    assert parse_seed("https://t.me/agnesodds1/").identifier == "agnesodds1"


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_an_empty_seed_is_refused(bad):
    with pytest.raises(ValueError, match="Empty seed"):
        parse_seed(bad)


@pytest.mark.parametrize("bad", ["abc", "@ab", "not a username!", "user.name"])
def test_an_unparseable_seed_explains_the_accepted_forms(bad):
    with pytest.raises(ValueError, match="use @username"):
        parse_seed(bad)


def test_the_target_is_immutable():
    """A seed kind must not be changed after it is decided — the invite/username split is
    what routes the target to a rate-limited call or a cheap one."""
    import dataclasses
    target = parse_seed("@agnesodds1")
    with pytest.raises(dataclasses.FrozenInstanceError):
        target.kind = PRIVATE_INVITE


# ---------------------------------------------------------------- naming a channel to look at
# `parse_target` is the launch box's parser. It differs from `parse_seed` in exactly one way
# that matters, and that difference is a bug the seed parser would introduce if it were reused
# directly: `_BARE_USERNAME_RE` is `[A-Za-z0-9_]{4,}`, so a numeric channel id parses as a
# *username* and gets sent to `get_entity` as a handle. That resolve always fails, and it fails
# as "no such username" — which reads as the channel being gone.

def test_a_numeric_id_is_a_channel_not_a_username():
    target = seeds.parse_target("2138301371")
    assert target.channel_id == 2138301371
    assert target.seed is None
    assert not target.needs_resolve


def test_the_seed_parser_would_have_read_that_as_a_handle():
    """The regression this exists to prevent, pinned rather than described."""
    assert seeds.parse_seed("2138301371").identifier == "2138301371"


def test_a_bot_api_style_id_loses_its_minus_one_hundred_prefix():
    """The same channel is -1002138301371 to the bot API and 2138301371 over MTProto. An
    analyst copying from either must land on the same row."""
    assert seeds.parse_target("-1002138301371").channel_id == 2138301371


def test_a_plain_negative_id_keeps_its_digits():
    assert seeds.parse_target("-2138301371").channel_id == 2138301371


def test_the_in_app_link_form_is_a_channel_id():
    """t.me/c/<internal>/<message> is what Telegram's own 'copy link' produces for a private
    channel, and the number is the channel."""
    assert seeds.parse_target("https://t.me/c/2138301371/8874").channel_id == 2138301371


def test_a_handle_still_needs_resolving():
    target = seeds.parse_target("@rummyking")
    assert target.channel_id is None
    assert target.needs_resolve
    assert target.seed.identifier == "rummyking"


def test_a_link_still_needs_resolving():
    assert seeds.parse_target("https://t.me/rummyking").seed.identifier == "rummyking"


def test_an_invite_is_carried_as_an_invite():
    target = seeds.parse_target("https://t.me/+AbCdEf123")
    assert target.seed.is_invite
    assert target.seed.identifier == "AbCdEf123"


def test_identifier_reads_the_same_whichever_half_is_set():
    assert seeds.parse_target("2138301371").identifier == "2138301371"
    assert seeds.parse_target("@rummyking").identifier == "rummyking"


def test_an_empty_target_is_refused():
    with pytest.raises(ValueError):
        seeds.parse_target("   ")


def test_nonsense_is_refused():
    with pytest.raises(ValueError):
        seeds.parse_target("!!")


# ---------------------------------------------------------------- percent-encoded links
def test_a_percent_encoded_invite_is_read_as_an_invite():
    """`%2B` is `+`. `https://t.me/%2BpXWgfsKdWNQ5ZGRl` arrived in a real filing and was
    refused as unreadable, which reads as "that channel does not exist" rather than "we did
    not decode your link"."""
    seed = seeds.parse_seed("https://t.me/%2BpXWgfsKdWNQ5ZGRl")
    assert seed.kind == seeds.PRIVATE_INVITE
    assert seed.identifier == "pXWgfsKdWNQ5ZGRl", "the hash is case-sensitive and opaque"
    assert seeds.parse_target("https://t.me/%2BpXWgfsKdWNQ5ZGRl").seed == seed


def test_decoding_changes_nothing_for_a_string_that_carries_no_escapes():
    """A username cannot contain a percent sign, so this may not become a second parsing rule
    that ordinary targets travel through."""
    for text in ("@mahadev_book", "https://t.me/lotus_book", "t.me/joinchat/AbC-123"):
        assert seeds.parse_seed(text) == seeds.parse_seed(text.replace("%", ""))
