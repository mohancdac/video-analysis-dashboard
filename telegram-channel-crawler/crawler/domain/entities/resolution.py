"""What a resolve target turned out to be, stated without Telegram.

`resolve_entity` used to branch on `isinstance(entity, User)` and read attributes off a
Telethon object, which put MTProto types in the middle of the decision. The adapter
classifies the answer into one of `KINDS`; the use case branches on that.
"""

from dataclasses import dataclass

#: Already a member of the private channel — the full chat came back with the invite.
INVITE_MEMBER = "invite_member"
#: A private-invite preview. Telegram sends **no channel id** on this path.
INVITE_PREVIEW = "invite_preview"
#: A public handle that resolved to a bot, a person, or a crawlable channel.
BOT = "bot"
USER = "user"
CHANNEL = "channel"
#: Resolved to something else entirely — a chat forum, a sticker set.
OTHER = "other"

KINDS = (INVITE_MEMBER, INVITE_PREVIEW, BOT, USER, CHANNEL, OTHER)


@dataclass(frozen=True)
class ResolvedTarget:
    """One resolve answer. Fields are populated per kind; the rest stay None."""

    kind: str
    channel_id: int = None
    #: The bot's or user's Telegram id, for the kinds that have no channel.
    user_id: int = None
    #: The handle Telegram actually reported, which may differ from what was asked for.
    username: str = None
    title: str = ""
    #: None, never "", so an upsert preserves a description it already holds. A resolve
    #: returns a Channel, which carries no bio at all — `GetFullChannel` is the only source.
    description: str = None
    member_count: int = None
    is_broadcast: bool = None
    access_hash: int = None
    #: Telegram's restriction text, flattened for `domain/policy/bans.py`, or "".
    restriction_detail: str = ""
    #: The invite needs an admin to approve each join, so it cannot be used unattended.
    request_needed: bool = False
    #: The Telethon class name, used only in the message explaining an OTHER outcome.
    type_name: str = ""

    @property
    def is_invite(self):
        return self.kind in (INVITE_MEMBER, INVITE_PREVIEW)

    @property
    def is_crawlable(self):
        return self.kind in (INVITE_MEMBER, CHANNEL)
