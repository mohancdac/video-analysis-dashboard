"""Crawl public and private Telegram channels and preserve evidence."""

import argparse
import asyncio
import os
import sys
import random
import time
import traceback

from telethon import TelegramClient, errors, functions
from telethon.tl.types import (
    Channel,
    Chat,
    User,
    InputPeerChannel,
    ChannelParticipantsAdmins,
    ChannelParticipantCreator,
)
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
from telethon.tl.functions.channels import GetFullChannelRequest

import config
import db_pg as db
import process_manager
from crawler.adapters.persistence.postgres.crawl.seeds import SeedRegistry
from crawler.domain.extraction import extractors
from crawler.domain.extraction import seeds as seed_kinds
from crawler.domain.policy import bans
from crawler.domain.policy import fetch_window
from crawler.domain.policy import frontier
from crawler.domain.policy import media as policy_media
from crawler.domain.policy import progress as progress_policy
from crawler.adapters.storage.filesystem import FilesystemMediaStore
from crawler.adapters.telegram.telethon_source import TelethonMessageSource
from crawler.domain.errors import ChannelPrivate, FloodWait
from crawler.domain.errors import PermanentCrawlError as _PermanentCrawlError
from crawler.domain.errors import RetryableCrawlError as _RetryableCrawlError
from crawler.domain.errors import error_reason as _error_reason
from crawler.domain.ports.message_source import ChannelRef
import account_manager


# The reference patterns now live in crawler.domain.extraction.extractors so the backfill script and the
# promotion-context detector match exactly what the crawler matches. Re-exported here
# because this module has referenced them by these names since the first version.
TME_LINK_RE = extractors.TME_LINK_RE
MENTION_RE = extractors.MENTION_RE
INVITE_LINK_RE = extractors.INVITE_LINK_RE
WHATSAPP_LINK_RE = extractors.WHATSAPP_LINK_RE

# Reference discovery, bot/reserved-name classification and the invite/username structural
# guess now live in extractors too, alongside the patterns above. Re-exported under the old
# names: `extract_refs` is patched by name in tests/test_worker_fetch_window.py, and this
# module has called the rest by these names since the first version.
extract_refs = extractors.extract_refs
is_bot_username = extractors.is_bot_username

# The crawl error types now live in crawler.domain.errors so use cases can raise and catch
# them without importing the worker, and so the Telethon adapter has domain vocabulary to
# translate MTProto exceptions into. Re-exported under the old names because these are
# raised and caught throughout this module.
#
# One behavioural difference: the domain RetryableCrawlError leaves delay_seconds as None
# when no figure was supplied, rather than defaulting to config.RETRY_DELAY_SECONDS — a
# domain module has no business reading config. The default is applied where it belongs, at
# the one place in main() that sleeps (see `_retry_delay`). `_error_reason` has no such
# difference — it never touched config — so it is re-exported as-is under its old name;
# `_error_reason` rather than `error_reason` because tests/test_task_errors.py calls it that.
RetryableCrawlError = _RetryableCrawlError
PermanentCrawlError = _PermanentCrawlError


def _retry_delay(exc):
    """How long to wait before retrying. Telegram's figure when it gave one, else our own."""
    return getattr(exc, "delay_seconds", None) or config.RETRY_DELAY_SECONDS


#: The name gate, built once per worker process. Lazy because building it reads the prompt
#: file, and a worker running with the filter switched off should not need it to exist.
_NAME_JUDGE = None
_NAME_JUDGE_BUILT = False


class NameGateUnavailable(RuntimeError):
    """The gate has stopped answering, and the crawl must not carry on without it.

    There is no keyword list behind it any more. A worker that keeps going while every name
    comes back undecided is a worker that skips every channel it meets — the crawl stops
    expanding with nothing failing and no task recording why, and the first sign would be
    somebody noticing weeks of missing evidence. Stopping is louder and cheaper.
    """


def name_judge():
    """The `NameJudge` this worker asks, or None when the filter is switched off.

    Composition root, the same job this module already does for `config` values. A gate that
    cannot be *built* — a missing prompt file, say — is fatal rather than ignored: with no
    fallback rule, carrying on would mean skipping every channel discovered for the rest of
    the run.
    """
    global _NAME_JUDGE, _NAME_JUDGE_BUILT
    if _NAME_JUDGE_BUILT:
        return _NAME_JUDGE
    if not config.ENFORCE_NICHE_FILTER:
        _NAME_JUDGE_BUILT = True
        print("[name-gate] ENFORCE_NICHE_FILTER is off; everything discovered is queued")
        return None

    from crawler.adapters.llm.lmstudio import LmStudioNameJudge
    prompt = ""
    if config.NAME_GATE_SEND_PROMPT:
        with open(config.NAME_GATE_PROMPT_FILE, encoding="utf-8") as f:
            prompt = f.read()
    _NAME_JUDGE = LmStudioNameJudge(
        url=config.NAME_GATE_URL, model=config.NAME_GATE_MODEL, prompt=prompt,
        timeout=config.NAME_GATE_TIMEOUT, send_prompt=config.NAME_GATE_SEND_PROMPT,
        attempts=config.NAME_GATE_ATTEMPTS, retry_delay=config.NAME_GATE_RETRY_DELAY)
    _NAME_JUDGE_BUILT = True
    print(f"[name-gate] {config.NAME_GATE_MODEL} at {config.NAME_GATE_URL}"
          f"{'' if config.NAME_GATE_SEND_PROMPT else ' (using the server preset)'}")
    return _NAME_JUDGE


def matches_niche(title, description):
    """Whether a channel is in the crawl's scope, from its name.

    The model decides and nothing else does: `NICHE_KEYWORDS` was removed on 2026-09-02
    because 76% of confirmed gambling channels were invisible to it. `frontier.decide_niche`
    owns the rule and argues the cost of that; this supplies the tunables and the adapter, the
    same pattern `_retry_delay` uses for `config.RETRY_DELAY_SECONDS`.

    Raises `NameGateUnavailable` once the gate has given up on `NAME_GATE_UNDECIDED_LIMIT`
    names. Deliberately an exception rather than a return value: every caller already treats a
    False as "skip this channel and carry on", which is exactly the behaviour that must not
    continue when the reason is that nothing is answering.
    """
    judge = name_judge()
    judged = None
    if judge is not None:
        # The port's contract is that this never raises. Belt and braces anyway: a crawl must
        # not end because a local HTTP server did something unexpected.
        try:
            judged = judge.judge(f"{title or ''} {description or ''}".strip())
        except Exception as exc:  # noqa: BLE001 - see above
            print(f"[name-gate] judge raised: {exc}")
            judged = None

        limit = config.NAME_GATE_UNDECIDED_LIMIT
        if limit and judge.stats()["undecided"] >= limit:
            raise NameGateUnavailable(
                f"the name gate has not answered for {limit} channels. Nothing decides what "
                f"is in scope, so every discovery would be skipped. Check LM Studio at "
                f"{config.NAME_GATE_URL}.")

    return frontier.decide_niche(judged=judged, enforce=config.ENFORCE_NICHE_FILTER)


def resolve_is_invite(conn, target_identifier):
    """Decide whether a resolve/join target is a private-invite hash or a public @username.

    Trust the discovery-time type recorded in observations (authoritative); only guess from
    the string shape when the identifier was never observed with a type. This keeps mixed-case
    usernames off the ban-prone CheckChatInvite path."""
    otype = db.get_observation_type(conn, target_identifier)
    if otype == "PRIVATE_INVITE":
        return True
    if otype == "PUBLIC_USERNAME":
        return False
    return extractors.structural_is_invite(target_identifier)


# collect_message_urls moved to crawler.adapters.telegram.telethon_source as
# collect_link_urls. Reading URLs out of inline-keyboard buttons and text_url entities is
# MTProto-specific, so it belongs behind the boundary — RawMessage.text_for_extraction now
# carries the result.


#: When this worker last refreshed the index. Process-local: the advisory lock below is what
#: actually coordinates between workers, so this only saves a lock attempt per loop.
_last_intel_refresh = 0.0

#: A fixed key for `pg_try_advisory_lock`. Any constant works as long as nothing else in this
#: database uses it; it is written in hex so it is recognisable in `pg_locks`.
_INTEL_LOCK_KEY = 0x1E7E1


def refresh_intel_index(conn, run, *, now=None, interval=None):
    """Rebuild the searchable index from what has been collected since last time.

    **The index is a projection, and nothing was rebuilding it.** `project_run` raised
    `no such run schema: 'default'` after the single-dataset move — the run name is not the
    schema name — so it had not run since the merge. Reverse Lookup answered from a three-day
    old snapshot missing 33% of domains, 25% of URLs and 42% of channels, and every absence
    looked exactly like an honest miss.

    Run from the worker because a worker is the thing that changes the data, so the index
    heals itself with no operator step. That is the property that failed: a rebuild somebody
    has to remember is a rebuild that stops happening.

    **One worker at a time.** `pg_try_advisory_lock` returns rather than waits, so the other
    two carry on crawling instead of queueing behind a 15-second projection. Failure is
    logged and swallowed: the index being stale is bad, a crawl stopping because the index
    could not be rebuilt is worse.
    """
    interval = config.INTEL_REFRESH_SECONDS if interval is None else interval
    if not interval:
        return None
    global _last_intel_refresh
    now = time.time() if now is None else now
    if now - _last_intel_refresh < interval:
        return None
    _last_intel_refresh = now

    from crawler.adapters.persistence.postgres.intel.projection import IntelProjection
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT pg_try_advisory_lock(%s)", (_INTEL_LOCK_KEY,))
            if not cur.fetchone()[0]:
                return None
        try:
            started = time.time()
            counts = IntelProjection(conn).project_run(run)
            conn.commit()
            print(f"[intel] refreshed in {time.time() - started:.1f}s: "
                  f"{counts['selectors']} selectors, {counts['observations']} observations")
            return counts
        finally:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_INTEL_LOCK_KEY,))
            conn.commit()
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"[intel] refresh failed, continuing: {exc}")
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


def _settle_seed(conn, identifier, status, reason):
    """Record a seed's outcome and why, when the crawl reaches a terminal state for it.

    Only the *success* path told the registry anything, so a seed whose resolve failed or
    turned out to be a person stayed at "waiting" indefinitely with an empty reason column.
    Measured on the live data: 151 seeds showed as waiting and **none of them was**; 101 had a
    failed task, 15 were bot handles that never got a task at all, and the page could not say
    so about any of them.

    Best-effort by design. A seed's bookkeeping must never be the thing that fails a crawl,
    and `mark_by_identifier` matches nothing when the identifier did not come from a seed.
    """
    try:
        SeedRegistry(conn).mark_by_identifier(identifier, status, error=reason)
    except Exception as exc:  # noqa: BLE001 - see the docstring
        print(f"      [seed] could not record outcome for {identifier}: {exc}")


def _restriction_detail(entity):
    """Telegram's restriction text for a resolved entity, or "" when it is not restricted.

    Flattened to the `<platform>/<reason>: <text>` form `domain/policy/bans.py` parses — the
    two have to stay in step, since a shape that module cannot read lands the channel in the
    UNKNOWN category and loses which authority acted.
    """
    if not getattr(entity, "restricted", False):
        return ""
    reasons = getattr(entity, "restriction_reason", None) or []
    return "; ".join(
        f"{getattr(r, 'platform', '?')}/{getattr(r, 'reason', '?')}: {getattr(r, 'text', '')}"
        for r in reasons) or "restricted (no reason given)"


async def recheck_status(client, conn, channel_id, target_identifier, account_id):
    """Ask Telegram whether one channel is still up. One API call, analyst-initiated.

    A separate task type rather than a re-fetch: `fetch_history` takes the `InputPeerChannel`
    path whenever the account already holds an `access_hash`, and an InputPeer carries no
    restriction data at all — which is why a ban landing after the first resolve was never
    noticed. This asks the one question directly.

    Every outcome is recorded, including "still live" and including a failure. A check that
    ran and found nothing changed is new information: it moves the clock forward, and the
    clock is what lets a report say "still promoting as of the 7th" instead of "the database
    says live".
    """
    target = target_identifier or channel_id
    try:
        entity = await client.get_entity(target)
    except errors.FloodWaitError as exc:
        raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
    except (errors.ChannelPrivateError, errors.UsernameNotOccupiedError,
            errors.UsernameInvalidError) as exc:
        # Gone, or no longer reachable by this account. Distinguished from a ban: Telegram is
        # not saying it violated anything, it is saying there is nothing there — and a report
        # that called that a takedown would be asserting something nobody established.
        db.record_status_check(conn, channel_id, "gone", f"{type(exc).__name__}: {exc}",
                               checked_by=bans.CHECKED_BY_CRAWL)
        print(f"[status] {channel_id}: gone ({type(exc).__name__})")
        return "gone"
    except Exception as exc:
        raise PermanentCrawlError(f"status check failed for {target}: {exc}") from exc

    detail = _restriction_detail(entity)
    state = "banned" if detail else "live"
    db.record_status_check(conn, channel_id, state, detail,
                           checked_by=bans.CHECKED_BY_CRAWL)
    print(f"[status] {channel_id}: {state}" + (f" — {detail}" if detail else ""))
    return state


def followup_params(conn, task_id):
    """The parameters a task should hand to the task it creates, or None.

    A resolve queued by an analyst is not the thing they asked for — the *fetch* is, and they
    described it: 3,000 messages, oldest first, from May, run as this account. That description
    is on the resolve because the resolve has to happen first, and it has to survive the hop or
    the request quietly becomes an ordinary 300-message pass with nothing to say it changed.

    Only the instructions travel. `requested_at` is dropped so the fetch stamps its own, and
    anything a handler wrote for itself stays behind — the window, the pin, who asked and the
    launch id are the whole contract between the two rows.

    `launch` is what lets the page follow a job across the hop. Without it the panel would have
    to guess which fetch belongs to which resolve, and a resolve has no channel id to guess
    with — see `InvestigationRepository.chain`.
    """
    params = db.get_task_params(conn, task_id) or {}
    # `"limit" in params` alone is not the test for "a window was specified", and reading it
    # that way silently dropped the most expensive request the page can make: a whole-history
    # window serialises to `{"all": True}` with no `limit` key at all, so `carried` came out
    # empty and the fetch ran at the config default. Observed live -- an analyst asked for
    # every message and got 300, with nothing anywhere to say the request had changed.
    has_window = "limit" in params or params.get("all")
    carried = fetch_window.from_params(params).as_params() if has_window else {}
    for key in ("account_id", "account_label", "requested_by", "launch"):
        if params.get(key) is not None:
            carried[key] = params[key]
    return carried or None


async def resolve_entity(client, conn, task_id, target_identifier, account_id,
                        origin=frontier.DISCOVERED):
    """Combines old resolve_public and check_invite, and probes for access capability."""
    db.record_task_progress(conn, task_id, progress_policy.report(
        progress_policy.RESOLVING, note=f"asking Telegram about {target_identifier}"))
    followup = followup_params(conn, task_id)
    is_invite = resolve_is_invite(conn, target_identifier)

    match = INVITE_LINK_RE.fullmatch(target_identifier)

    try:
        if is_invite:
            invite_hash = match.group(1) if match else target_identifier
            result = await client(CheckChatInviteRequest(invite_hash))

            # ChatInviteAlready: we're already a member — the full chat (with id + access_hash)
            # is attached, so record it and queue the read directly.
            if hasattr(result, "chat"):
                # ChatInviteAlready carries ONLY .chat — it has no .about, .participants_count
                # or .broadcast of its own. Reading those off `result` (as this used to) always
                # hit the getattr default, so every already-joined channel was written with
                # 0 members / blank description / broadcast=False. Read them off the chat, and
                # leave genuinely-unknown fields as None so the upsert preserves what we have.
                chat = result.chat
                channel_id = chat.id
                title = getattr(chat, "title", "")
                description = getattr(chat, "about", None) or None
                member_count = getattr(chat, "participants_count", None)
                is_broadcast = getattr(chat, "broadcast", None)
                db.upsert_channel(conn, channel_id, None, title, description, member_count, is_broadcast, 1, "DISCOVERED", "PRIVATE")
                if hasattr(result.chat, "access_hash"):
                    db.upsert_channel_access(conn, channel_id, account_id, result.chat.access_hash, capability='MEMBER', join_method="already_joined")
                db.update_observation_resolution(conn, target_identifier, channel_id)
                db.mark_invite_handled(conn, target_identifier, "invite_member")
                db.create_task(conn, channel_id, "FETCH_HISTORY", params=followup)
                return

            # ChatInvite (not yet a member): Telegram returns NO channel_id here, so we can't
            # create a channel row / observation resolution until we actually join. The old
            # code left the observation unresolved, so the scheduler re-checked this invite on
            # every tick — an infinite CheckChatInvite loop that caused multi-hour flood bans.
            # Mark the hash terminal now (never re-check it) and, if it's in-niche and joinable,
            # queue a JOIN that will import the invite and learn the real channel_id.
            title = getattr(result, "title", "")
            description = getattr(result, "about", "")
            request_needed = getattr(result, "request_needed", False)
            niche_match = matches_niche(title, description)

            if niche_match and not request_needed:
                # Canonicalize the bare hash as an invite observation so the JOIN task (keyed
                # by the bare hash) is reliably recognized as an invite — even when the resolve
                # target was a link form. It stays skip-listed, so it is never re-resolved.
                db.upsert_observation(conn, "PRIVATE_INVITE", invite_hash)
                db.mark_invite_handled(conn, target_identifier, "invite_join_queued")
                db.mark_invite_handled(conn, invite_hash, "invite_join_queued")
                # The instructions travel one more hop: resolve -> join -> fetch. A private
                # channel is the case where an analyst most needs the window they asked for,
                # and it is the case with the most steps to lose it in.
                db.create_task(conn, None, "JOIN_CHANNEL", target_identifier=invite_hash,
                               params=followup)
            else:
                reason = ("this channel approves join requests by hand, so the invite cannot "
                          "be used unattended" if request_needed
                          else "the channel does not match the crawl's niche vocabulary")
                db.mark_invite_handled(conn, target_identifier, "invite_skipped")
                # On the task row, not only in stdout. This path completes the task
                # successfully and queues nothing, so an analyst watching the panel saw
                # "Finished" and no messages, with the reason in a log that rolls. A settled
                # outcome is still an outcome and it has to travel. Seen live 2026-08-11.
                db.record_task_progress(conn, task_id, progress_policy.report(
                    progress_policy.DONE,
                    note=f"invite not followed: {reason}"))
                print(f"Skipping invite {invite_hash} ({reason})")
            return

        else:
            entity = await client.get_entity(target_identifier)

            # A plain @handle can resolve to a person, not a channel. Bots are useful shared
            # infrastructure (record them); plain users are out of scope — just add them to
            # the skip-list so they're neither crawled nor endlessly re-resolved. Either way
            # complete the task cleanly.
            if isinstance(entity, User):
                uname = (getattr(entity, "username", None) or target_identifier).lstrip("@")
                if getattr(entity, "bot", False):
                    db.record_bot_resolution(conn, uname, entity.id)
                    # Skip-list it too. record_bot_resolution stores the bot as an entity but
                    # leaves the OBSERVATION unresolved, so without this the scheduler re-queues
                    # the same handle every tick — an endless resolve loop (seen with @spying,
                    # which burned 10 resolves). Bots are recorded, never crawled.
                    db.mark_non_channel(conn, target_identifier, "bot")
                    _settle_seed(conn, target_identifier, seed_kinds.NOT_A_CHANNEL,
                                 "resolved to a bot; bots are recorded but never crawled")
                else:
                    db.mark_non_channel(conn, target_identifier, "user")
                    _settle_seed(conn, target_identifier, seed_kinds.NOT_A_CHANNEL,
                                 "resolved to a Telegram user, not a channel")
                return

            if not isinstance(entity, (Channel, Chat)):
                db.mark_non_channel(conn, target_identifier, "other")
                _settle_seed(conn, target_identifier, seed_kinds.NOT_A_CHANNEL,
                             f"resolved to a {type(entity).__name__}, which is not crawlable")
                return

            title = getattr(entity, "title", "") or ""
            is_broadcast = isinstance(entity, Channel) and getattr(entity, "broadcast", False)
            
            # description/member_count are None, not ""/0: resolving a username returns a
            # Channel, which carries neither (participants_count is only on ChannelFull —
            # fetch_channel_full below gets it). Passing ""/0 wrote those placeholders over
            # real values, because the upsert only preserves on NULL.
            db.upsert_channel(conn, entity.id, target_identifier, title, None, None, is_broadcast, 1, "DISCOVERED", "PUBLIC")
            db.update_observation_resolution(conn, target_identifier, entity.id)
            # Close the loop for the seed registry. Matching is by identifier and writes
            # nothing when this target was never seeded, so the crawl does not need to know
            # where the work came from — which is what keeps this one line rather than a
            # branch threaded through the resolve path.
            SeedRegistry(conn).mark_by_identifier(
                target_identifier, seed_kinds.RESOLVED, channel_id=entity.id)
            db.record_crawl_origin(conn, entity.id, frontier.inherits(origin))

            # Telegram geo-blocks channels that "violated local laws". The block follows the
            # ACCOUNT's region, so an Indian (+91) account reading an India-restricted gambling
            # channel receives an EMPTY history with no error. Record it here (the full entity
            # is only available at resolve time) so fetch_history can report it honestly
            # instead of silently storing zero messages.
            # Recorded on BOTH outcomes, not only when restricted. A restriction can be
            # lifted — `all/porn` says so in its own text — and a flag that only ever goes one
            # way would keep a recovered channel on the banned list forever. This is also the
            # only place a re-resolve refreshes the disposition, so writing "not restricted"
            # is what makes the check meaningful rather than a one-way latch.
            detail = _restriction_detail(entity)
            # Attributed to the crawl, not left blank. A state with no checker cannot be
            # told apart from an analyst's deliberate check, and those are different claims:
            # this one is a by-product of a resolve queued for another reason.
            db.record_status_check(conn, entity.id,
                                   "banned" if detail else "live", detail,
                                   checked_by=bans.CHECKED_BY_CRAWL)
            if detail:
                print(f"[restricted] @{target_identifier}: {detail}")

            # A username resolved by get_entity means it's public and readable, so skip the
            # extra limit=1 probe call and queue the fetch directly. fetch_history handles the
            # rare private/join case itself (see ChannelPrivateError there).
            access_hash = getattr(entity, "access_hash", None)
            db.upsert_channel_access(conn, entity.id, account_id, access_hash, capability='READABLE')
            # Inherit the tier that got us here: a seed resolved at ADMIN_SEED whose fetch
            # dropped to DISCOVERED would just wait behind the whole queue instead.
            db.create_task(conn, entity.id, "FETCH_HISTORY",
                           origin=frontier.inherits(origin), params=followup)
                
    except errors.FloodWaitError as exc:
        raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
    except Exception as exc:
        raise PermanentCrawlError(f"could not resolve {target_identifier}: {exc}") from exc


# Forward sources already resolved this worker run — avoids re-calling get_chat() for a
# source that appears in many forwarded messages (was 1 API call per forwarded message).
_FWD_SOURCES_SEEN = set()

def open_media_store():
    """The media store, or None when downloading is switched off.

    Returns None rather than a no-op store so the call site reads as a decision: media is off,
    nothing is attempted, and no directory is created on a box that did not ask for one.
    """
    if not getattr(config, "DOWNLOAD_MEDIA", False):
        return None
    return FilesystemMediaStore(config.MEDIA_ROOT)


async def store_message_media(conn, source, msg, channel_id, store, run=None):
    """Download a message's attachment, store it by content hash, and link it to the message.

    Its own function rather than another block inside `fetch_history`, which already carries
    six concerns. Everything here is best-effort: a channel's history is worth far more than
    any one image, so a failure is recorded and the crawl moves on.

    **This has to happen now.** Telegram file references expire within the hour, so the bytes
    can only be fetched through the live message during the crawl that produced it. There is
    no "download it later" version of this function.
    """
    wanted, why = policy_media.should_download(
        msg.media_kind, msg.media_size, msg.media_mime,
        file_name=msg.media_file_name,
        want_video=getattr(config, "DOWNLOAD_VIDEO", False),
        want_apk=getattr(config, "DOWNLOAD_APK", False))
    if not wanted:
        return None

    # Fast path: a file id already resolved to a hash means we hold these bytes and can skip
    # the transfer. Operators repost one creative across every channel they run, so on this
    # workload it is the common case rather than an edge case.
    known = db.sha_for_file_id(conn, msg.media_file_id)
    if known:
        db.record_media(conn, channel_id, msg.message_id, known, None, None, None,
                        grouped_id=msg.grouped_id, reuse=True, run=run)
        return known

    try:
        # The transfer ceiling has to match the one `should_download` approved against, or an
        # APK it accepted at 60MB arrives truncated at the image limit — a partial file whose
        # hash is stable, plausible and wrong.
        cap = (policy_media.APK_MAX_BYTES
               if policy_media.looks_like_apk(msg.media_file_name, msg.media_mime)
               else policy_media.MAX_BYTES)
        data = await source.download_media(msg, max_bytes=cap)
    except FloodWait:
        # Re-raised by the adapter and meaningful: the caller backs the whole channel off
        # rather than hammering on through the rest of its media.
        raise
    except Exception as exc:  # noqa: BLE001 - see the docstring
        # `!r`, not `{exc}`. `asyncio.TimeoutError` stringifies to the empty string, so the
        # plain form printed "download failed for msg 2028: " and named the one failure that
        # matters most here -- a transfer that stopped moving -- with nothing at all.
        print(f"      [media] download failed for msg {msg.message_id}: {exc!r}")
        return None

    if not data:
        return None

    obj = store.put(data)
    eligible, skip_reason = obj.ocr_eligible()
    db.record_media(conn, channel_id, msg.message_id, obj.sha256, obj.size, obj.format,
                    obj.mime, grouped_id=msg.grouped_id,
                    skip_reason=None if eligible else skip_reason, run=run)
    db.remember_file_id(conn, msg.media_file_id, obj.sha256)
    return obj.sha256


async def handle_forward_source(client, conn, msg, src_id, account_id):
    """Resolve a forwarded-from channel ONCE, store its access_hash, and queue it for crawl.

    Forwards are the strongest relationship signal, so we now actually crawl the source
    (niche-permitting) instead of only drawing a graph edge. Best-effort: get_chat may
    flood/fail, in which case we just keep the edge and move on.
    """
    if not db.channel_needs_fetch(conn, src_id):
        return
    try:
        # msg is a domain RawMessage; the live Telethon object comes off provider_handle.
        # Reading the source from the entity Telegram already attached to the message costs
        # nothing, where get_entity(src_id) would spend a rate-limited resolve per channel
        # and fails outright for sources this account cannot address directly.
        telethon_message = getattr(msg, "provider_handle", None) or msg
        source = await telethon_message.forward.get_chat()
    except Exception as exc:
        print(f"[forward] {src_id}: get_chat failed ({type(exc).__name__})")
        return
    if not isinstance(source, (Channel, Chat)):
        return
    username = getattr(source, "username", None)
    title = getattr(source, "title", None) or ""
    niche = 1 if matches_niche(title, "") else 0
    db.upsert_channel(conn, source.id, username, title, niche_match=niche)
    if not niche:
        print(f"[forward] {source.id} (@{username}) skipped by niche filter")
        return
    access_hash = getattr(source, "access_hash", None)
    if access_hash:
        db.upsert_channel_access(conn, source.id, account_id, access_hash, capability="READABLE")
        db.create_task(conn, source.id, "FETCH_HISTORY")
        print(f"[forward] queued FETCH_HISTORY for forwarded source {source.id} (@{username})")
    elif username:
        db.create_resolve_task_if_new(conn, username)


async def fetch_channel_admins(client, conn, entity, channel_id):
    """Best-effort capture of a channel's owner + admins (the operators).

    Many broadcast channels restrict the admin list, so any error here is swallowed —
    admins are a bonus signal, not required for the crawl to succeed.
    """
    try:
        admins = await client.get_participants(entity, filter=ChannelParticipantsAdmins())
    except Exception as exc:
        print(f"[admins] {channel_id}: not available ({type(exc).__name__})")
        return
    count = 0
    for u in admins:
        try:
            part = getattr(u, "participant", None)
            role = "creator" if isinstance(part, ChannelParticipantCreator) else "admin"
            display = " ".join(x for x in [getattr(u, "first_name", None), getattr(u, "last_name", None)] if x) or None
            db.record_channel_admin(conn, channel_id, u.id, getattr(u, "username", None), display, role)
            count += 1
        except Exception:
            continue
    if count:
        print(f"[admins] {channel_id}: recorded {count} admin(s)/owner(s)")


async def fetch_channel_full(client, conn, entity, channel_id, already_fetched):
    """Fills in subscriber count and channel bio — the two fields nothing else returns.

    participants_count and `about` live on ChannelFull, not Channel. resolve_entity only ever
    sees a Channel (from get_entity) or a ChatInviteAlready, so neither could supply them:
    that is why every channel read 0 members with a blank description. This is the one call
    that has them, so it costs 1 request — issued once per channel (keyed on full_fetched_at,
    not on the values, since a channel legitimately having no bio must not look pending
    forever), so re-crawls do not pay for it.

    Returns the description when it learns one, else None.
    """
    if already_fetched:
        return None
    try:
        full = await client(GetFullChannelRequest(entity))
    except errors.FloodWaitError:
        raise  # let fetch_history's handler turn this into a retryable backoff
    except Exception as exc:
        # Basic groups (Chat, not Channel) and revoked access land here — a bonus signal,
        # never a reason to fail the crawl.
        print(f"[full] {channel_id}: not available ({type(exc).__name__})")
        return None

    fc = getattr(full, "full_chat", None)
    about = (getattr(fc, "about", None) or "").strip() or None
    members = getattr(fc, "participants_count", None)
    db.record_channel_full(conn, channel_id, about, members)
    print(f"[full] {channel_id}: members={members if members is not None else '?'}, bio={'yes' if about else 'no'}")
    return about


async def join_channel(client, conn, task_id, channel_id, target_identifier, account_id):
    if not target_identifier:
        raise PermanentCrawlError("No target identifier provided for JOIN_CHANNEL")

    db.record_task_progress(conn, task_id, progress_policy.report(
        progress_policy.JOINING, note=f"joining {target_identifier}"))
    followup = followup_params(conn, task_id)

    try:
        match = INVITE_LINK_RE.fullmatch(target_identifier)
        if resolve_is_invite(conn, target_identifier):
            invite_hash = match.group(1) if match else target_identifier
            result = await client(ImportChatInviteRequest(invite_hash))
            chat = result.chats[0] if hasattr(result, "chats") and result.chats else None
        else:
            result = await client(functions.channels.JoinChannelRequest(channel=target_identifier))
            chat = result.chats[0] if hasattr(result, "chats") and result.chats else None

        # The join response carries the real chat (id + access_hash) — the authoritative
        # source of the channel id, especially for invite-hash joins where the task's own
        # channel_id was unknown (NULL) until now.
        if chat and hasattr(chat, "access_hash"):
            db.upsert_channel_access(conn, chat.id, account_id, chat.access_hash, capability='MEMBER', join_method="join_task")
            # The join response is the first (often only) time we see this channel's metadata —
            # for an invite-hash join there was no channel row at all before now. Record what
            # it carries instead of throwing it away and leaving the row title-less.
            db.upsert_channel(
                conn, chat.id, getattr(chat, "username", None), getattr(chat, "title", None),
                member_count=getattr(chat, "participants_count", None),
                is_broadcast=getattr(chat, "broadcast", None),
                visibility="PUBLIC" if getattr(chat, "username", None) else "PRIVATE",
                status=None,
            )
            db.create_task(conn, chat.id, "FETCH_HISTORY", params=followup)

    except errors.FloodWaitError as exc:
        raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
    except errors.UserAlreadyParticipantError:
        # Already joined. We can only record access/queue a read when we know the channel id;
        # an invite-hash join with no known id just completes cleanly (the hash is already
        # marked handled, so it will not be re-checked).
        if channel_id is not None:
            db.upsert_channel_access(conn, channel_id, account_id, capability='MEMBER')
            db.create_task(conn, channel_id, "FETCH_HISTORY", params=followup)
        else:
            print(f"[join] already a participant of invite {target_identifier}; no channel id to record")
    except Exception as exc:
        if channel_id is not None:
            db.upsert_channel_access(conn, channel_id, account_id, capability='BLOCKED', join_blocked_reason=str(exc))
        db.block_task(conn, task_id)

async def fetch_history(client, conn, task_id, channel_id, account_id,
                       origin=frontier.DISCOVERED, run=db.DEFAULT_RUN):
    # Stamp the tier on the channel before reading it. Everything this crawl discovers
    # here inherits from it (decayed by frontier.inherited_origin), which is what makes a
    # seed's neighbours get looked at next instead of joining the back of the queue.
    db.record_crawl_origin(conn, channel_id, origin)
    with conn.cursor() as cur:
        cur.execute("SELECT access_hash FROM channel_access WHERE channel_id = %s AND account_id = %s", (channel_id, account_id))
        row = cur.fetchone()
        
    access_hash = row[0] if row else None
    if not access_hash:
        try:
            entity = await client.get_entity(channel_id)
        except Exception as exc:
            raise PermanentCrawlError(f"Could not get entity for {channel_id}: {exc}")
    else:
        entity = InputPeerChannel(channel_id, access_hash)
        
    # What this pass is asked to read. An analyst describes it on the Investigation page and it
    # travels on the task; everything the crawl itself queues carries no window at all and gets
    # the ordinary newest-first pass at the config depth.
    #
    # `from_params` never raises. A task queued before windows existed, or one hand-edited into
    # nonsense, has to run as an ordinary fetch — refusing it would turn a cosmetic mistake in
    # a JSON blob into a channel nobody ever reads.
    params = db.get_task_params(conn, task_id)
    window = fetch_window.from_params(params, default_limit=config.MESSAGES_PER_CHANNEL)
    limit = window.limit
    if window.as_params() != {"limit": config.MESSAGES_PER_CHANNEL}:
        print(f"  [fetch_history] channel {channel_id}: {window.describe()}"
              + ("  [narrowed: the classifier will not be re-run]"
                 if not window.is_representative else ""))
    db.record_task_progress(conn, task_id, progress_policy.report(
        progress_policy.FETCHING, done=0, total=limit, note=window.describe()))

    discovered = []
    message_texts = []
    media_count = 0
    channel_extracted_domains = set()
    raw_message_records = []

    # Messages arrive as domain RawMessage values through the MessageSource port, so this
    # loop no longer touches a Telethon object. MTProto quirks — the per-account access_hash,
    # URLs hidden in buttons and disguised hyperlinks, reading a forward's source off the
    # header — are handled in crawler.adapters.telegram.telethon_source and translated there.
    source = TelethonMessageSource(client, lambda cid: access_hash,
                                   media_timeout=config.MEDIA_DOWNLOAD_TIMEOUT)
    ref = ChannelRef(channel_id=channel_id)
    media_store = open_media_store()

    read_count = 0
    stopped_early = False
    try:
        async for msg in source.iter_messages(ref, limit, window=window):
            # Counted before the filter, and reported as the count. Telegram sent this message
            # whether or not the window keeps it, so it is what the pass has actually got
            # through -- a progress line counting only what survived a text-only filter would
            # crawl forward at a fraction of the true rate and read as a stall.
            read_count += 1
            if progress_policy.should_report(read_count):
                # An analyst's "Stop reading" only merges a flag into params (see
                # InvestigationRepository.request_stop) -- checked here, on the same round trip
                # as the progress write, rather than on every message, so a stop costs nothing
                # extra and is noticed within REPORT_EVERY_MESSAGES of being pressed.
                if db.stop_requested(conn, task_id):
                    stopped_early = True
                    db.record_task_progress(conn, task_id, progress_policy.report(
                        progress_policy.FETCHING, done=read_count, total=limit,
                        note=f"stopped after {read_count} messages"))
                    break
                db.record_task_progress(conn, task_id, progress_policy.report(
                    progress_policy.FETCHING, done=read_count, total=limit,
                    note=(f"{len(message_texts)} kept, {media_count} with an attachment"
                          if window.is_narrowed
                          else f"{media_count} with an attachment")))

            # The caller-side half of the filtering. Telegram has no "no attachment" filter,
            # so a text-only read is done here -- see `fetch_window.accepts`.
            if not window.accepts(has_text=bool(msg.text), has_media=msg.has_media):
                continue

            message_texts.append(msg.text)
            if msg.has_media:
                media_count += 1

            # The visible text is stored and searched as-is; extraction runs over
            # `text_for_extraction`, which appends the URLs hidden in buttons and text_url
            # entities so button invites, redirect domains and bot referrals are caught.
            enriched_t = msg.text_for_extraction

            db.upsert_message_evidence(
                conn, channel_id, msg.message_id, msg.date, msg.text, msg.has_media
            )
            db.record_raw_message(conn, channel_id, msg.message_id, msg.raw)

            # `window.download_media` is the speed lever, and it is the only control here that
            # changes how long a fetch takes rather than what it returns. One transfer per
            # attachment is what makes a media-heavy channel take hours: the messages arrive in
            # batches of a hundred, the files arrive one at a time.
            #
            # What is lost is bounded and worth stating: no OCR text, no image hash for reverse
            # lookup, no APK. What is kept is everything the message itself carries — the text,
            # the indicators, the edges, and `has_media` on the evidence row, so a post that
            # carried an attachment still says so. Nothing here biases the classifier, which is
            # why this does not suppress re-scoring.
            #
            # A later pass can still collect the files, but it has to re-read the messages:
            # Telegram file references expire, so there is no download-it-later from what is
            # stored now.
            if msg.has_media and media_store is not None and window.download_media:
                try:
                    await store_message_media(conn, source, msg, channel_id, media_store,
                                              run=run)
                except FloodWait:
                    # The one failure worth abandoning the channel for: pressing on would
                    # spend the account's remaining budget earning a longer wait.
                    raise
                except Exception as exc:  # noqa: BLE001
                    # Media is an enrichment; the message itself is the evidence and was
                    # stored above. Letting an attachment failure escape marked the whole
                    # FETCH_HISTORY retryable — and unknown errors are retryable by design —
                    # so the task came back forever and one sticker with a string file id
                    # stopped the entire queue.
                    #
                    # No savepoint and no rollback: `main` sets `conn.autocommit = True`
                    # (see below), so each statement commits on its own and a failed one
                    # leaves nothing to unwind. A SAVEPOINT here raised
                    # NoActiveSqlTransaction, which is worth stating so it is not re-added.
                    print(f"      [media] skipped msg {msg.message_id}: {exc}")

            # `msg.raw` is Telethon's own `to_dict()`, so its entity list is exactly the shape
            # stored in raw_messages — the crawl and the backfill read phone spans the same
            # way rather than through two implementations that can drift.
            entities = extractors.extract_entities(
                enriched_t, entities=(msg.raw or {}).get("entities") or ())
            channel_extracted_domains.update(entities.get("domains", []))
            db.record_entities(conn, channel_id, msg.message_id, entities)

            # Is this message naming a successor channel ("backup channel @x", "if this one
            # is banned join @x")? Recorded here so the scheduler can promote that target
            # immediately — a successor is normally named once and would otherwise be
            # deferred for lack of corroboration until the ban has already happened.
            for promo in extractors.detect_promotion_context(enriched_t):
                db.record_promotion(conn, channel_id, msg.message_id, promo, msg.date)

            # Kept for the per-channel classification pass below, which needs every
            # message's text and entities together. This used to double as the ClickHouse
            # batch; ClickHouse was removed 2026-08-10.
            raw_message_records.append((
                channel_id,
                msg.message_id,
                msg.date,
                msg.text,
                list(entities.get("urls", [])),
                list(entities.get("domains", [])),
                [w["address"] for w in entities.get("crypto_wallets", [])],
                list(entities.get("phones", [])),
                list(entities.get("emails", [])),
                msg.has_media
            ))

            for obs_type, identifier, edge_type in extract_refs(enriched_t):
                # Bots are shared infrastructure, not channels to crawl. A Telegram bot
                # username always ends in "bot", so route those straight to the bots
                # entity + channel_bots junction and skip the resolve pipeline entirely.
                if obs_type == "PUBLIC_USERNAME" and is_bot_username(identifier):
                    db.record_channel_bot(conn, channel_id, identifier)
                    db.add_edge(conn, channel_id, f"bot:{identifier}", None, "bot",
                                msg.message_id, msg.date)
                    continue
                db.upsert_observation(conn, obs_type, identifier, from_channel=channel_id)
                db.add_edge(conn, channel_id, identifier, None, edge_type,
                            msg.message_id, msg.date)
                discovered.append((obs_type, identifier))

            # Forward source: the channel id came off the message header, no API call.
            if msg.is_forward:
                src_id = msg.forwarded_from_channel_id
                # Record the forward edge for every message (cheap DB op, gives edge weight).
                db.add_edge(conn, channel_id, f"channel:{src_id}", src_id, "forward",
                            msg.message_id, msg.date)
                # Resolve + queue the source only once per run (dedups the expensive get_chat).
                if src_id not in _FWD_SOURCES_SEEN:
                    _FWD_SOURCES_SEEN.add(src_id)
                    await handle_forward_source(client, conn, msg, src_id, account_id)
    except ChannelPrivate:
        # Can't read without joining. Route to a JOIN task (by username if we have one)
        # instead of retrying a read that can only keep failing.
        with conn.cursor() as cur:
            cur.execute("SELECT username FROM channels WHERE channel_id = %s", (channel_id,))
            row = cur.fetchone()
        uname = row[0] if row and row[0] else None
        db.upsert_channel_access(conn, channel_id, account_id, capability="JOIN_REQUIRED")
        if uname:
            db.create_task(conn, channel_id, "JOIN_CHANNEL", target_identifier=uname)
            raise PermanentCrawlError("channel is private; queued JOIN_CHANNEL")
        raise PermanentCrawlError("channel is private and has no public username to join")

    if stopped_early:
        # Not narrowing: this window carried no search/media/content filter, so the messages
        # it did read are an unbiased prefix of the history, same shape as any count-capped
        # fetch. Scored below exactly as one -- see fetch_window.is_representative.
        print(f"[{channel_id}] Stopped by request after {read_count} messages read "
              f"({len(message_texts)} kept). Scored normally below.")
    # FloodWait and the other crawl errors are already domain types with the right retry
    # semantics — re-wrapping them here would discard Telegram's supplied delay.

    # Discovery only records observations/edges (done in the loop above). Deciding which
    # of these become crawl work is the scheduler's job — db.schedule_new_targets, called
    # once per loop tick in main(). fetch_history no longer creates tasks directly.

    # Channel metadata for both the admin-fetch decision and the analysis pipeline (one query).
    with conn.cursor() as cur:
        cur.execute("SELECT title, username, description, is_broadcast, restricted, restriction_reason, full_fetched_at "
                    "FROM channels WHERE channel_id = %s", (channel_id,))
        ch_row = cur.fetchone()
        title = ch_row[0] or "" if ch_row else ""
        username = ch_row[1] or "" if ch_row else ""
        desc = ch_row[2] or "" if ch_row else ""
        is_broadcast = ch_row[3] if ch_row else None
        restricted = ch_row[4] if ch_row else False
        restriction_reason = ch_row[5] if ch_row else None
        full_fetched_at = ch_row[6] if ch_row else None

    # A restricted channel hands a blocked account an empty history with NO error. Marking
    # that DONE makes a censored channel look like an empty one, which is how four seeds
    # silently produced nothing. Flag it so the operator can see it needs another account.
    if restricted and not message_texts:
        db.upsert_channel(conn, channel_id, status="RESTRICTED")
        print(f"[{channel_id}] RESTRICTED — no messages readable by this account: {restriction_reason}")
        return

    # Subscriber count + bio. Runs before analyze_channel because the bio is part of the
    # classifier's input, and it was empty for every channel until now.
    if config.FETCH_FULL_CHANNEL:
        full_desc = await fetch_channel_full(client, conn, entity, channel_id, full_fetched_at is not None)
        if full_desc:
            desc = full_desc

    # Capture the channel's owner/admins (the operators). Best-effort: many broadcast
    # channels hide their admin list, so the call almost always fails there (see the logs)
    # — skip it for public broadcast channels to save an API call, and honour the global
    # FETCH_ADMINS toggle. Groups/megagroups (where the list is usually readable) still run.
    if config.FETCH_ADMINS and not is_broadcast:
        await fetch_channel_admins(client, conn, entity, channel_id)

    db.upsert_channel(conn, channel_id, status="DONE")

    # **A narrowed fetch does not re-score the channel.** `analyze_channel` summarises whatever
    # it is handed, and a window filtered to documents or searched for one word hands it a
    # deliberately biased sample — so scoring it would replace a verdict drawn from a channel's
    # whole history with one drawn from forty pictures, and a channel would get *safer* the
    # more precisely an analyst looked at it. The rule is stated once, in
    # `domain/policy/fetch_window.py`; this reads it.
    #
    # Everything above still ran: observations, edges, media and promotions are additive facts
    # that a filtered read can only add to. It is the summary that a partial view must not
    # rewrite. A re-scan from stored evidence (the button beside this on the page) is the right
    # way to fold the new messages into the score, because it reads all of them.
    # The second half of the same rule, and it needs a fact the window cannot supply: whether
    # anything is already stored. A pass that read nothing would otherwise hand the classifier
    # an empty list, and an empty list scores "Unclassified (0 Messages)" at 0/100 — erasing a
    # real verdict on a channel whose messages are sitting in the database. See
    # `fetch_window.may_rescore`.
    stored_count = db.count_channel_messages(conn, channel_id)
    if fetch_window.may_rescore(window, messages_read=len(message_texts),
                                messages_stored=stored_count):
        db.record_task_progress(conn, task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"{len(message_texts)} messages"))
        language, risk, result, reasons, india = extractors.analyze_channel(title, username, desc, message_texts, media_count, list(channel_extracted_domains))
        db.update_channel_classification(conn, channel_id, language, risk, result, reasons, india)
    elif not window.is_representative:
        print(f"[{channel_id}] Narrowed fetch ({window.describe()}) — {len(message_texts)} "
              f"messages stored, classifier NOT re-run. Press 'Re-scan stored messages' to "
              f"fold them into the score from the full history.")
        db.record_task_progress(conn, task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"{len(message_texts)} kept; narrowed fetch, not re-scored"))
    else:
        # Read nothing, but the channel already holds evidence. Says which kind of nothing it
        # got, because "no new messages" and "this channel is empty" are different findings and
        # only one of them is true here.
        print(f"[{channel_id}] Read 0 messages ({window.describe()}) but {stored_count} are "
              f"already stored — verdict left as it was rather than reset to 0/100. Press "
              f"'Re-scan stored messages' to score the stored history.")
        db.record_task_progress(conn, task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"0 read, {stored_count} already stored; verdict kept, not re-scored"))


def load_seeds(conn, run=None):
    """Feed the global seed registry's outstanding targets into this run's observations.

    Reads `crawl.seeds`. Seeds are recorded as observations; `schedule_new_targets` promotes
    them to resolve tasks, same as any other reference. Their priority is not left to that
    path, though — the seed's task is created at ADMIN_SEED origin when it is added, so it
    outranks discovered work regardless of what the frontier would have scored it.
    """
    registry = SeedRegistry(conn)
    targets = registry.pending_targets()
    for target in targets:
        db.upsert_observation(conn, target.kind, target.identifier)
    print(f"Loaded {len(targets)} seed reference(s) from the registry.")
    return len(targets)


async def run_single_task(client, conn, session_name, account_id, task_id):
    """Executes exactly one queued task, then returns. The one-shot path.

    An analyst pressing "fetch more" on the Investigation page wants that one channel pulled
    now — not a full crawl pass that drains the queue and spends the account's resolve budget
    on unrelated work. So this claims only the named task and stops.

    References discovered here ARE promoted to resolve tasks by the caller (see main), which
    ticks the scheduler once this returns. Skipping that tick used to leave every link found
    by a re-fetch stranded: @agnesodds1's 3000-message re-fetch recorded 15 observations,
    five of them t.me links to live betting channels, and none were ever queued because no
    normal pass happened to run afterwards.
    """
    claim = db.claim_specific_task(conn, task_id, account_id)
    if not claim:
        print(f"[{session_name}] Task {task_id} is not claimable by this account "
              f"(already taken, finished, or no read access to the channel). Nothing to do.")
        return False

    _tid, channel_id, target_identifier, task_type, origin = claim
    print(f"[{session_name}] One-shot: {task_type} (Channel {channel_id}, "
          f"Target {target_identifier})")
    # Named, not just "started". The account is half of what an analyst chose, and a panel that
    # says which one picked the job up is the only place the choice can be confirmed to have
    # been honoured -- `assigned_to` holds an account id, which nobody reading a page knows.
    db.record_task_progress(conn, task_id, progress_policy.report(
        progress_policy.CLAIMED, note=f"running on {session_name}"))
    try:
        if task_type == "FETCH_HISTORY":
            await fetch_history(client, conn, task_id, channel_id, account_id,
                                origin=origin)
        elif task_type == "RECHECK_STATUS":
            await recheck_status(client, conn, channel_id, target_identifier, account_id)
        elif task_type == "JOIN_CHANNEL":
            await join_channel(client, conn, task_id, channel_id, target_identifier, account_id)
        elif task_type == "RESOLVE_ENTITY":
            await resolve_entity(client, conn, task_id, target_identifier, account_id,
                                 origin=origin)
        else:
            print(f"[{session_name}] Unknown task type: {task_type}")
            db.fail_task(conn, task_id, retry=False,
                         reason=f"unknown task type {task_type!r} -- this worker is running "
                                f"code older than whatever queued it")
            return False
        db.link_promotions_to_channels(conn)
        db.complete_task(conn, task_id)
        print(f"[{session_name}] One-shot task {task_id} finished.")
        return True
    except PermanentCrawlError as exc:
        db.fail_task(conn, task_id, retry=False, reason=_error_reason(exc))
        print(f"[{session_name}] One-shot task {task_id} failed permanently: {exc}")
    except RetryableCrawlError as exc:
        # Left PENDING for a normal worker to retry; a one-shot process must not sit
        # sleeping off a flood wait the analyst cannot see.
        db.fail_task(conn, task_id, retry=True, reason=_error_reason(exc))
        if isinstance(exc, FloodWait):
            db.report_flood_wait(conn, account_id, _retry_delay(exc))
        print(f"[{session_name}] One-shot task {task_id} hit a retryable error "
              f"({exc}); left queued for a normal worker.")
    except Exception as exc:
        traceback.print_exc()
        db.fail_task(conn, task_id, retry=True, reason=_error_reason(exc))
        print(f"[{session_name}] One-shot task {task_id} errored: {exc}")
    return False


async def main(session_name, phone_number, run, task_id=None):
    # Bound before anything can fail, because the `finally` at the bottom reads it. A shutdown
    # during startup must not turn into a NameError on the way out.
    in_flight = None
    print(f"[{session_name}] Bound to run '{run}'.")
    db.init_db(drop_first=False, run=run)

    # Use this account's own api_id/api_hash (falls back to .env) so numbers stay isolated.
    api_id, api_hash = account_manager.get_credentials(session_name)
    client = TelegramClient(session_name, api_id, api_hash)
    await client.connect()
    if not await client.is_user_authorized():
        # client.start() prompts on stdin for the login code. A worker launched from the UI
        # has stdin closed, so that prompt dies with an EOFError buried in a traceback and
        # the task is left PENDING with no visible reason. Refuse the login attempt unless
        # this really is an interactive run.
        interactive = sys.stdin is not None and sys.stdin.isatty()
        if not phone_number or not interactive:
            raise RuntimeError(
                f"Session '{session_name}' is not authorized (the .session file exists but "
                f"Telegram has invalidated or logged it out). Log it in interactively with: "
                f"python worker.py --session {session_name} --phone <NUMBER>  — or use "
                f"login.py. A background worker cannot answer the login code prompt.")
        await client.start(phone=phone_number)

    try:
        me = await client.get_me()
        print(f"[{session_name}] Logged in as: {me.username or me.id}")
        # `run` explicitly: there is no process-wide active run to fall back to any more,
        # and a fallback is what let one analyst's selection redirect another's queries.
        with db.get_db(run) as conn:
            conn.autocommit = True
            account_id = db.get_or_create_account(conn, me.username or str(me.id), session_name)

            # One-shot mode: run the single task we were launched for and exit. No seed
            # loading — this process is an analyst's targeted request, not a crawl pass.
            if task_id is not None:
                await run_single_task(client, conn, session_name, account_id, task_id)
                # Tick the scheduler anyway. The reason this was originally skipped — "don't
                # spend the account's budget on unrelated work" — confuses two different
                # costs: schedule_new_targets only INSERTs rows, it makes no Telegram calls.
                # Claiming is what costs budget, and this process exits without claiming
                # again. Without the tick, anything the re-fetch discovered sat unresolved
                # until some later crawl pass happened to run, which for an analyst-driven
                # investigation may be never.
                promoted = db.schedule_new_targets(conn)
                if promoted:
                    print(f"[{session_name}] Scheduler queued {promoted} new target(s) "
                          f"from the re-fetch.")
                return

            # Per-account resolve cap: paces this number to its own trust level, falling
            # back to the global config default when unset (see account_manager.get_rate_limit).
            resolve_cap = account_manager.get_rate_limit(session_name)
            # Stricter sub-cap for CheckChatInvite (the ban-prone resolve), never above the
            # overall resolve budget.
            invite_cap = min(getattr(config, "INVITE_CHECKS_PER_HOUR", resolve_cap), resolve_cap)
            print(f"[{session_name}] Resolve cap: {resolve_cap}/hr (invite checks: {invite_cap}/hr).")
            # Publish what this process is *actually* running with. The cap is read once,
            # here, so a later edit in the Account Manager applies to the next start and not
            # to this process — and until this file existed the two were indistinguishable
            # from the UI, leaving a worker on a stale budget looking correctly configured.
            # Same reasoning for the name gate. It is the only thing deciding what is in
            # scope now, so it is built here — at startup, where a missing prompt file or an
            # unreachable model is a loud failure — rather than at the first invite hours in.
            judge = name_judge()
            process_manager.write_worker_runtime(session_name, {
                "resolves_per_hour": resolve_cap,
                "invite_checks_per_hour": invite_cap,
                "name_gate": (config.NAME_GATE_MODEL if judge is not None else None),
                "started_at": time.time(),
                "run": run,
            })

            load_seeds(conn, run)
            promoted = db.schedule_new_targets(conn)  # promote seeds into resolve tasks
            print(f"[{session_name}] Scheduler queued {promoted} new target(s) from seeds.")

            processed = 0
            idle_cycles = 0
            MAX_IDLE_CYCLES = 20  # ~20 min of nothing-to-do before ending the pass
            while processed < config.MAX_CHANNELS_PER_RUN:
                # Self-imposed resolve rate cap: only allow a new resolution if this account
                # is under RESOLVES_PER_HOUR for the rolling hour. Fetching/analysis of
                # already-resolved channels (cheap, flood-safe) continues regardless.
                used = db.resolves_in_last_hour(conn, account_id)
                used_invites = db.invite_checks_in_last_hour(conn, account_id)
                allow_resolve = used < resolve_cap
                allow_invite = used_invites < invite_cap
                claim = db.claim_next_task(conn, account_id, allow_resolve=allow_resolve, allow_invite=allow_invite)
                if not claim:
                    # Resolve budget (overall or invite sub-cap) spent but resolves are waiting →
                    # pause, keep the worker alive, and resume when the rolling hour frees a slot
                    # (fetches also flow back in as new channels get resolved).
                    if (not allow_resolve or not allow_invite) and db.has_pending_resolves(conn):
                        idle_cycles += 1
                        if idle_cycles > MAX_IDLE_CYCLES:
                            print(f"[{session_name}] Resolve budget spent and no other work for a while — stopping.")
                            break
                        print(f"[{session_name}] Resolve cap reached (resolves {used}/{resolve_cap}/hr, "
                              f"invites {used_invites}/{invite_cap}/hr), no fetch work pending — "
                              f"waiting 60s for a slot ({idle_cycles}/{MAX_IDLE_CYCLES}).")
                        await asyncio.sleep(60)
                        continue
                    print(f"[{session_name}] No ready queue items, stopping.")
                    break
                idle_cycles = 0

                task_id, channel_id, target_identifier, task_type, origin = claim
                # Remembered so shutdown can hand it back. A CLAIMED row with no process
                # behind it blocks its own replacement -- `open_fetch_task` will not queue a
                # channel that already has an open task -- and nothing recovers it until the
                # six-hour lease expires, because `release_abandoned_claims` cannot tell a dead
                # worker from one sitting in a flood wait. Stopping the workers, or restarting
                # the console that owns them, stranded every in-flight channel for six hours.
                in_flight = task_id
                print(f"[{session_name}] Executing: {task_type} (Channel {channel_id}, Target {target_identifier})")
                db.record_task_progress(conn, task_id, progress_policy.report(
                    progress_policy.CLAIMED, note=f"running on {session_name}"))
                
                try:
                    if task_type == "RESOLVE_ENTITY":
                        await resolve_entity(client, conn, task_id, target_identifier, account_id,
                                             origin=origin)
                    elif task_type == "JOIN_CHANNEL":
                        await join_channel(client, conn, task_id, channel_id, target_identifier, account_id)
                    elif task_type == "FETCH_HISTORY":
                        await fetch_history(client, conn, task_id, channel_id, account_id,
                                            origin=origin)
                    elif task_type == "RECHECK_STATUS":
                        await recheck_status(client, conn, channel_id, target_identifier,
                                             account_id)
                    else:
                        print(f"[{session_name}] Unknown task type: {task_type}")
                        
                    # Loop-breaker: a RESOLVE_ENTITY that "succeeds" without leaving the target
                    # resolved (no channel row, not skip-listed) will be re-promoted by the
                    # scheduler on the very next tick, forever. This bug class has bitten twice
                    # — private invites, then bot handles — so enforce the invariant centrally
                    # instead of trusting every branch of resolve_entity to be terminal.
                    if task_type == "RESOLVE_ENTITY" and target_identifier:
                        if not db.is_identifier_settled(conn, target_identifier):
                            db.mark_non_channel(conn, target_identifier, "unresolved_noop")
                            _settle_seed(conn, target_identifier, seed_kinds.NOT_A_CHANNEL,
                                         "resolved without producing a crawlable channel")
                            print(f"[{session_name}]  [loop-guard] {target_identifier} resolved to "
                                  f"nothing crawlable — skip-listed so it is not re-queued.")

                    db.complete_task(conn, task_id)
                    print(f"[{session_name}]  [ok]")
                    # Cheap: returns immediately unless the interval has elapsed AND this
                    # worker wins the advisory lock.
                    refresh_intel_index(conn, run)
                except PermanentCrawlError as exc:
                    db.fail_task(conn, task_id, retry=False, reason=_error_reason(exc))
                    # A resolve that permanently fails (dead username, expired invite, not a
                    # channel) is remembered so it is never re-resolved on a later pass — this
                    # is where most wasted API calls came from.
                    if task_type == "RESOLVE_ENTITY" and target_identifier:
                        db.mark_non_channel(conn, target_identifier, "dead")
                        # And tell the seed registry, if this came from a seed. Only the
                        # success path did that, so a seed whose resolve failed sat at
                        # "waiting" forever with nothing to say why — 101 of 151 in the live
                        # data. `mark_by_identifier` matches nothing when it was not a seed.
                        SeedRegistry(conn).mark_by_identifier(
                            target_identifier, seed_kinds.FAILED, error=str(exc)[:400])
                    print(f"[{session_name}]  [failed] {exc}")
                except RetryableCrawlError as exc:
                    db.fail_task(conn, task_id, retry=True, reason=_error_reason(exc))
                    # isinstance, not a substring of the message. This was
                    # `"flood wait" in str(exc).lower()`, which silently stops detecting a
                    # flood the moment anyone rewords the error — and the consequence of
                    # missing one is retrying against an account Telegram just limited.
                    is_flood = isinstance(exc, FloodWait)
                    delay = _retry_delay(exc)
                    if is_flood:
                        db.report_flood_wait(conn, account_id, delay)
                    # Don't freeze the worker for a long flood wait. Short waits are slept off;
                    # a long one ends the pass cleanly (task stays PENDING) — resume after the
                    # cooldown via a new Start.
                    if is_flood and delay > config.MAX_FLOOD_SLEEP_SECONDS:
                        print(f"[{session_name}]  Flood wait {delay}s exceeds cap "
                              f"({config.MAX_FLOOD_SLEEP_SECONDS}s) — stopping pass; task {task_id} left PENDING.")
                        break
                    print(f"[{session_name}]  [retry in {delay}s] {exc}")
                    await asyncio.sleep(delay)
                except Exception as exc:
                    traceback.print_exc()
                    db.fail_task(conn, task_id, retry=True, reason=_error_reason(exc))
                    print(f"[{session_name}]  [retry] Unknown error: {exc}")
                    
                # Backup claims are recorded against a raw handle, before we know whether it
                # is a channel. Re-join them here so a successor that has since resolved
                # shows up linked on the watchlist instead of as a loose string.
                db.link_promotions_to_channels(conn)

                # Scheduler tick: promote any references this task just discovered into
                # new resolve tasks (deduped). Discovery and scheduling stay separate.
                db.schedule_new_targets(conn)

                in_flight = None
                processed += 1
                # Randomise the inter-call gap across [MIN, MAX] so the cadence looks less robotic.
                lo = getattr(config, "REQUEST_DELAY_MIN", 1.5)
                hi = getattr(config, "REQUEST_DELAY_MAX", 4.5)
                if hi < lo:
                    lo, hi = hi, lo
                await asyncio.sleep(random.uniform(lo, hi))
    except (KeyboardInterrupt, asyncio.CancelledError):
        # `process_manager.stop_worker` sends SIGINT before escalating, so this is the ordinary
        # way a worker is stopped -- from the Control Center, and from a console restart, since
        # the workers run inside that service's cgroup and go down with it.
        print(f"[{session_name}] Stopping.")
        raise
    finally:
        if in_flight is not None:
            # Hand the claim back rather than leaving it for the lease to time out. This worker
            # knows something `release_abandoned_claims` cannot: that nothing is behind this row
            # any more. Best-effort -- a shutdown that cannot reach the database must still
            # shut down.
            #
            # **On a NEW connection, and that is the whole fix.** `with db.get_db(run) as conn`
            # sits inside the `try`, so it unwinds *before* this `finally` runs and `conn` is
            # always closed by the time we get here. Every attempt failed with "connection
            # already closed" -- 33 of them, 0 successes -- and nothing noticed, because the
            # six-hour lease eventually recovered the task and the failure only ever showed as
            # a channel that could not be re-fetched until it did. `open_fetch_task` refuses a
            # channel with an open task, so each stop stranded whatever was mid-fetch for six
            # hours.
            try:
                with db.get_db(run) as release_conn:
                    release_conn.autocommit = True
                    if db.release_claim(release_conn, in_flight,
                                        reason=f"released on shutdown of {session_name}"):
                        print(f"[{session_name}] Returned task {in_flight} to the queue.")
            except Exception as exc:  # noqa: BLE001
                print(f"[{session_name}] Could not release task {in_flight}: {exc}")
        await client.disconnect()

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--session", default=config.SESSION_NAME, help="Session name for Telethon")
    parser.add_argument("--phone", default=config.PHONE,
                        help="Phone for first-time login only; a pre-authorized session needs none.")
    parser.add_argument("--run", default=os.getenv("CRAWLER_RUN", db.DEFAULT_RUN),
                        help="Run / output folder this worker writes to (isolated dataset).")
    parser.add_argument("--task-id", type=int, default=None,
                        help="One-shot mode: run only this queued task, then exit. Used by the "
                             "Investigation page's on-demand re-fetch.")
    args = parser.parse_args()

    asyncio.run(main(args.session, args.phone, args.run, args.task_id))
