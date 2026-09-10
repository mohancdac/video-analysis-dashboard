"""Ask Telegram what a target is, record the answer, and queue what follows.

Relocated from `worker.resolve_entity` unchanged — each branch's database sequence is pinned
by `tests/golden/resolve_entity.*.json`. Telegram is reached through `ask_telegram`, which
returns a `ResolvedTarget` so the branch table is domain vocabulary rather than Telethon types.
"""

from crawler.domain.entities import resolution
from crawler.domain.errors import RetryableCrawlError, PermanentCrawlError
from crawler.domain.extraction import extractors
from crawler.domain.extraction import seeds as seed_kinds
from crawler.domain.policy import bans
from crawler.domain.policy import fetch_window
from crawler.domain.policy import frontier
from crawler.domain.policy import progress as progress_policy


def followup_params(repo, task_id):
    """The parameters a task should hand to the task it creates, or None.

    A resolve queued by an analyst is not the thing they asked for — the *fetch* is, and they
    described it. That description rides on the resolve because the resolve has to happen
    first, and it has to survive the hop or the request quietly becomes an ordinary pass.

    `"limit" in params` alone is not the test for "a window was specified": a whole-history
    window serialises to `{"all": True}` with no `limit` key at all. Read that way, an analyst
    who asked for every message got 300, with nothing to say the request had changed.
    """
    params = repo.task_params(task_id) or {}
    has_window = "limit" in params or params.get("all")
    carried = fetch_window.from_params(params).as_params() if has_window else {}
    for key in ("account_id", "account_label", "requested_by", "launch"):
        if params.get(key) is not None:
            carried[key] = params[key]
    return carried or None


def is_invite_target(repo, target_identifier):
    """Whether this target is a private-invite hash rather than a public @username.

    Trusts the discovery-time type, and only guesses from the string shape when nothing
    recorded one — a 16-character invite hash is sixteen alphanumerics beginning with a
    letter, so the guess reads it as an ordinary username and sends it down the wrong path.
    """
    otype = repo.observation_type(target_identifier)
    if otype == "PRIVATE_INVITE":
        return True
    if otype == "PUBLIC_USERNAME":
        return False
    return extractors.structural_is_invite(target_identifier)


def settle_seed(seeds, identifier, status, reason):
    """Record a seed's outcome, best-effort.

    A seed's bookkeeping must never be the thing that fails a crawl, and `mark_by_identifier`
    matches nothing when the identifier did not come from a seed.
    """
    try:
        seeds.mark_by_identifier(identifier, status, error=reason)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"      [seed] could not record outcome for {identifier}: {exc}")


async def resolve_target(*, repo, seeds, target_identifier, task_id, account_id,
                         ask_telegram, name_gate, origin=frontier.DISCOVERED):
    """Resolve `target_identifier` and queue the work that follows from what it turned out to be.

    `ask_telegram(is_invite, invite_hash)` returns a `ResolvedTarget` and raises
    `RetryableCrawlError` for a flood wait; every other failure propagates and is wrapped as
    permanent here, which is what the inline version did with one try block around the lot.

    `name_gate(title, description)` decides whether an invite preview is in scope. It is a
    network call to a local model, so it is injected rather than reached for.
    """
    repo.record_progress(task_id, progress_policy.report(
        progress_policy.RESOLVING, note=f"asking Telegram about {target_identifier}"))
    followup = followup_params(repo, task_id)
    is_invite = is_invite_target(repo, target_identifier)

    match = extractors.INVITE_LINK_RE.fullmatch(target_identifier)
    invite_hash = (match.group(1) if match else target_identifier) if is_invite else None

    try:
        found = await ask_telegram(is_invite, invite_hash)

        if found.kind == resolution.INVITE_MEMBER:
            # Already a member: the full chat came back with the invite, so the id and hash are
            # in hand and the read can be queued directly.
            repo.record_channel(found.channel_id, username=None, title=found.title,
                                description=found.description,
                                member_count=found.member_count,
                                is_broadcast=found.is_broadcast, visibility="PRIVATE")
            if found.access_hash is not None:
                repo.record_access(found.channel_id, account_id, found.access_hash,
                                   capability="MEMBER", join_method="already_joined")
            repo.resolve_observation(target_identifier, found.channel_id)
            repo.mark_invite_handled(target_identifier, "invite_member")
            repo.queue_task(found.channel_id, "FETCH_HISTORY", params=followup)
            return

        if found.kind == resolution.INVITE_PREVIEW:
            # Telegram returns NO channel id here, so nothing can be resolved until a join
            # happens. Leaving the observation unresolved made the scheduler re-check the
            # invite every tick — an endless CheckChatInvite loop behind every multi-hour
            # flood ban in the logs. Mark it terminal now.
            if name_gate(found.title, found.description) and not found.request_needed:
                # Canonicalise the bare hash so the JOIN task, which is keyed by it, is
                # recognised as an invite even when the resolve target was a link form.
                repo.record_observation("PRIVATE_INVITE", invite_hash)
                repo.mark_invite_handled(target_identifier, "invite_join_queued")
                repo.mark_invite_handled(invite_hash, "invite_join_queued")
                # The instructions travel one more hop: resolve -> join -> fetch. A private
                # channel is where an analyst most needs the window they asked for, and it has
                # the most steps to lose it in.
                repo.queue_task(None, "JOIN_CHANNEL", target_identifier=invite_hash,
                                params=followup)
            else:
                reason = ("this channel approves join requests by hand, so the invite cannot "
                          "be used unattended" if found.request_needed
                          else "the channel does not match the crawl's niche vocabulary")
                repo.mark_invite_handled(target_identifier, "invite_skipped")
                # On the task row, not only in stdout. This path completes successfully and
                # queues nothing, so the panel showed "Finished" against zero messages with the
                # reason in a log that rolls. A settled outcome is still an outcome.
                repo.record_progress(task_id, progress_policy.report(
                    progress_policy.DONE, note=f"invite not followed: {reason}"))
                print(f"Skipping invite {invite_hash} ({reason})")
            return

        if found.kind == resolution.BOT:
            uname = (found.username or target_identifier).lstrip("@")
            repo.record_bot(uname, found.user_id)
            # Skip-list it too. `record_bot` stores the bot as an entity but leaves the
            # OBSERVATION unresolved, so without this the scheduler re-queues the same handle
            # every tick — an endless resolve loop. Bots are recorded, never crawled.
            repo.mark_non_channel(target_identifier, "bot")
            settle_seed(seeds, target_identifier, seed_kinds.NOT_A_CHANNEL,
                        "resolved to a bot; bots are recorded but never crawled")
            return

        if found.kind == resolution.USER:
            repo.mark_non_channel(target_identifier, "user")
            settle_seed(seeds, target_identifier, seed_kinds.NOT_A_CHANNEL,
                        "resolved to a Telegram user, not a channel")
            return

        if found.kind == resolution.OTHER:
            repo.mark_non_channel(target_identifier, "other")
            settle_seed(seeds, target_identifier, seed_kinds.NOT_A_CHANNEL,
                        f"resolved to a {found.type_name}, which is not crawlable")
            return

        # A crawlable channel. `description` and `member_count` stay None, not ""/0: resolving
        # a username returns a Channel, which carries neither, and writing placeholders over
        # real values is exactly what the upsert's preserve-on-NULL rule exists to avoid.
        repo.record_channel(found.channel_id, username=target_identifier, title=found.title,
                            description=None, member_count=None,
                            is_broadcast=found.is_broadcast, visibility="PUBLIC")
        repo.resolve_observation(target_identifier, found.channel_id)
        # Close the loop for the seed registry. Matching is by identifier and writes nothing
        # when this target was never seeded, so the crawl does not need to know where the work
        # came from — which is what keeps this one line rather than a branch threaded through.
        seeds.mark_by_identifier(target_identifier, seed_kinds.RESOLVED,
                                 channel_id=found.channel_id)
        repo.record_crawl_origin(found.channel_id, frontier.inherits(origin))

        # Telegram geo-blocks channels that "violated local laws", and the block follows the
        # ACCOUNT's region — so an Indian account reading an India-restricted channel receives
        # an EMPTY history with no error. Recorded on BOTH outcomes, not only when restricted:
        # a restriction can be lifted, and a one-way flag would keep a recovered channel on the
        # banned list forever. Attributed to the crawl, because a state with no checker cannot
        # be told apart from an analyst's deliberate check.
        detail = found.restriction_detail
        repo.record_status_check(found.channel_id, "banned" if detail else "live", detail,
                                 checked_by=bans.CHECKED_BY_CRAWL)
        if detail:
            print(f"[restricted] @{target_identifier}: {detail}")

        # A username resolved by get_entity is public and readable, so skip the extra probe
        # call and queue the fetch directly. The rare private case is handled by the fetch.
        repo.record_access(found.channel_id, account_id, found.access_hash,
                           capability="READABLE")
        # Inherit the tier that got us here: a seed resolved at ADMIN_SEED whose fetch dropped
        # to DISCOVERED would just wait behind the whole queue instead.
        repo.queue_task(found.channel_id, "FETCH_HISTORY",
                        origin=frontier.inherits(origin), params=followup)

    except RetryableCrawlError:
        # Already carries Telegram's own delay. Re-wrapping would discard it.
        raise
    except Exception as exc:  # noqa: BLE001
        raise PermanentCrawlError(f"could not resolve {target_identifier}: {exc}") from exc
