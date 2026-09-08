"""Working out what a hand-typed seed refers to.

Lifted verbatim in behaviour from `db_pg.add_seed_channel`, where the parsing sat wrapped
around a database write and so could not be tested without Postgres. It is pure string
work and belongs here.

The distinction it makes matters more than it looks: a `PRIVATE_INVITE` is resolved with
CheckChatInvite, which is the most ban-prone call the crawler makes and carries its own
stricter hourly budget. Misclassifying a username as an invite is how an account gets a
multi-hour flood wait, so the kind is decided once, at the point of entry, and recorded.
"""

import re
from dataclasses import dataclass
from urllib.parse import unquote

PUBLIC_USERNAME = "PUBLIC_USERNAME"
PRIVATE_INVITE = "PRIVATE_INVITE"

# ------------------------------------------------------------------------- seed outcomes
# What became of a seed after somebody nominated it. Recorded rather than inferred, so
# "have we tried this before" has an answer that does not depend on the target still being
# reachable — a seed that resolved to a channel since banned is exactly the case where
# reconstructing the history from live data fails.
QUEUED = "QUEUED"                 # accepted, waiting on a resolve
RESOLVED = "RESOLVED"             # became a channel; resolved_channel_id says which
NOT_A_CHANNEL = "NOT_A_CHANNEL"   # resolved to a user or a bot — do not try again
FAILED = "FAILED"                 # the resolve was attempted and did not succeed

SEED_STATUSES = (QUEUED, RESOLVED, NOT_A_CHANNEL, FAILED)

#: Statuses where re-submitting the same seed is pointless work rather than a retry. A
#: FAILED seed is deliberately absent: a flood wait or a temporary block is worth another
#: attempt, and refusing one would make a recoverable failure permanent.
SETTLED = (RESOLVED, NOT_A_CHANNEL)

def percent_decoded(text):
    """A pasted link with its percent-escapes resolved.

    **`%2B` is the one that matters.** A private invite is `t.me/+<hash>`, and a `+` survives
    a copy out of a browser bar, a redirect or a JSON field as `%2B` -- so
    `https://t.me/%2BpXWgfsKdWNQ5ZGRl` reached us from a real filing and was refused as
    unreadable, which reads as "that channel does not exist" rather than "we did not decode
    your link".

    Safe on anything else: a username cannot contain a percent sign, so decoding a string
    with no escapes returns it unchanged.
    """
    return unquote(text) if "%" in text else text


_TG_HOST = r"(?:t\.me|telegram\.me|telegram\.dog)"
_INVITE_RE = re.compile(_TG_HOST + r"/(?:joinchat/|\+)([a-zA-Z0-9_-]+)")
_PUBLIC_RE = re.compile(_TG_HOST + r"/([A-Za-z0-9_]{4,})")
_BARE_USERNAME_RE = re.compile(r"[A-Za-z0-9_]{4,}")


@dataclass(frozen=True)
class SeedTarget:
    """What a seed string resolved to: an observation kind and a canonical identifier."""

    kind: str
    identifier: str

    @property
    def is_invite(self):
        return self.kind == PRIVATE_INVITE


def parse_seed(text):
    """A SeedTarget for `text`, or ValueError if it is not something we can crawl.

    Accepts `@username`, a bare username, or a t.me / telegram.me / telegram.dog link
    including `joinchat/` and `+` invite forms.

    Usernames are lowercased because Telegram treats them case-insensitively and the
    observation tables key on the identifier. Invite hashes are **not** lowercased — they
    are opaque case-sensitive tokens, and folding one produces a hash that resolves to
    nothing.
    """
    seed = percent_decoded((text or "").strip().rstrip("/"))
    if not seed:
        raise ValueError("Empty seed provided.")

    invite = _INVITE_RE.search(seed)
    if invite:
        return SeedTarget(PRIVATE_INVITE, invite.group(1))

    public = _PUBLIC_RE.search(seed)
    if public:
        return SeedTarget(PUBLIC_USERNAME, public.group(1).lower())

    identifier = seed.lstrip("@").lower()
    if not _BARE_USERNAME_RE.fullmatch(identifier):
        raise ValueError(
            f"Could not parse '{text}' — use @username, a username, or a t.me link.")
    return SeedTarget(PUBLIC_USERNAME, identifier)


# ------------------------------------------------------------- naming a channel to look at
_INTERNAL_LINK_RE = re.compile(_TG_HOST + r"/c/(\d+)")


@dataclass(frozen=True)
class InvestigationTarget:
    """What an analyst typed into the launch box, as one of exactly two things.

    Either a numeric `channel_id` — which needs no resolve, because the id *is* the answer —
    or a `seed` naming something Telegram still has to identify. Never both.

    Kept apart from `SeedTarget` because a bare number is genuinely ambiguous and `parse_seed`
    reads it the wrong way: `_BARE_USERNAME_RE` is `[A-Za-z0-9_]{4,}`, so `2138301371` parses
    as the *username* "2138301371" and would be sent to `get_entity` as a handle. That resolve
    always fails, and it fails as "no such username", which reads as the channel being gone.
    """

    channel_id: int = None
    seed: SeedTarget = None

    @property
    def identifier(self):
        """One string naming the target, whichever half it is."""
        return str(self.channel_id) if self.channel_id is not None else self.seed.identifier

    @property
    def needs_resolve(self):
        """Whether Telegram has to be asked who this is before anything can be read."""
        return self.channel_id is None


def parse_target(text):
    """An `InvestigationTarget` for whatever was pasted, or ValueError.

    Accepts everything `parse_seed` does, plus a raw channel id and the in-app
    `t.me/c/<internal>/<message>` form that Telegram's own "copy link" produces for a private
    channel. Both of those are numeric, and the number is the channel — no resolve needed.

    A leading `-100` is stripped. Telegram's bot API prefixes broadcast channel ids that way
    and MTProto does not, so the same channel is `-1002138301371` in one place and
    `2138301371` in the other, and an analyst copying from either must land on the same row.
    """
    raw = percent_decoded((text or "").strip())
    if not raw:
        raise ValueError("Type a channel to investigate.")

    internal = _INTERNAL_LINK_RE.search(raw)
    if internal:
        return InvestigationTarget(channel_id=int(internal.group(1)))

    bare = raw.lstrip("@").strip()
    if bare.lstrip("-").isdigit():
        digits = bare.lstrip("-")
        if digits.startswith("100") and len(digits) > 10:
            digits = digits[3:]
        return InvestigationTarget(channel_id=int(digits))

    return InvestigationTarget(seed=parse_seed(raw))
