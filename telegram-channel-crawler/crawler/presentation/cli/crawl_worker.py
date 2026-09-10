"""Crawl public and private Telegram channels and preserve evidence."""

import argparse
import asyncio
import os
import sys
import time

from telethon import TelegramClient, errors, functions
from telethon.tl.types import (
    InputPeerChannel,
    ChannelParticipantsAdmins,
    ChannelParticipantCreator,
)
from telethon.tl.functions.messages import CheckChatInviteRequest, ImportChatInviteRequest
from telethon.tl.functions.channels import GetFullChannelRequest

import config
from crawler.adapters.persistence.postgres import schema
from crawler.adapters.persistence.postgres.account_repository import AccountRepository
from crawler.adapters.persistence.postgres.crawl_task_repository import CrawlTaskRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.adapters import worker_supervisor as process_manager
from crawler.adapters.persistence.postgres.crawl.seed_registry import SeedRegistry
from crawler.adapters.persistence.postgres.crawl_history_repository import CrawlHistoryRepository
from crawler.adapters.persistence.postgres.resolution_repository import ResolutionRepository
from crawler.adapters.persistence.postgres.task_run_repository import TaskRunRepository
from crawler.application.crawl.fetch_history_use_case import crawl_channel_history
from crawler.application.crawl.forward_source_use_case import handle_forward_source as forward_source
from crawler.application.crawl.join_channel_use_case import join_target
from crawler.application.crawl.channel_metadata_use_case import fetch_admins, fetch_profile
from crawler.application.crawl.crawl_pass_use_case import run_crawl_pass
from crawler.application.crawl.run_task_use_case import run_task
from crawler.application.crawl.recheck_status_use_case import recheck_status as check_status
from crawler.application.crawl.store_media_use_case import store_message_media as store_media
from crawler.application.crawl.resolve_entity_use_case import (
    followup_params as _followup_params,
    is_invite_target as _is_invite_target,
    resolve_target,
)
from crawler.domain.extraction import extractors
from crawler.domain.policy import frontier
from crawler.adapters.llm import name_gate
from crawler.adapters.persistence.postgres.intel.intel_refresh import refresh_intel_index
from crawler.adapters.storage.filesystem import open_media_store
from crawler.adapters.telegram.telethon_source import (
    TelethonMessageSource,
    classify_resolution,
    joined_channel,
    status_of,
)
from crawler.domain.errors import AlreadyJoined, ChannelGone, FloodWait
from crawler.domain.errors import PermanentCrawlError as _PermanentCrawlError
from crawler.domain.errors import RetryableCrawlError as _RetryableCrawlError
from crawler.domain.ports.message_source import ChannelRef
from crawler.adapters.telegram import account_manager


# The reference patterns now live in crawler.domain.extraction.extractors so the backfill script and the
# promotion-context detector match exactly what the crawler matches. Re-exported here
# because this module has referenced them by these names since the first version.
TME_LINK_RE = extractors.TME_LINK_RE
MENTION_RE = extractors.MENTION_RE
INVITE_LINK_RE = extractors.INVITE_LINK_RE
WHATSAPP_LINK_RE = extractors.WHATSAPP_LINK_RE

# The crawl error types now live in crawler.domain.errors so use cases can raise and catch
# them without importing the worker, and so the Telethon adapter has domain vocabulary to
# translate MTProto exceptions into. Re-exported under the old names because these are
# raised and caught throughout this module.
#
# One behavioural difference: the domain RetryableCrawlError leaves delay_seconds as None
# when no figure was supplied, rather than defaulting to config.RETRY_DELAY_SECONDS — a
# domain module has no business reading config. The default is applied where it belongs, at
# difference — it never touched config — so it is re-exported as-is under its old name;
# `_error_reason` rather than `error_reason` because tests/test_task_errors.py calls it that.
RetryableCrawlError = _RetryableCrawlError
PermanentCrawlError = _PermanentCrawlError










def resolve_is_invite(conn, target_identifier):
    """`is_invite_target` bound to a connection, for the callers not yet extracted."""
    return _is_invite_target(ResolutionRepository(conn), target_identifier)


# collect_message_urls moved to crawler.adapters.telegram.telethon_source as
# collect_link_urls. Reading URLs out of inline-keyboard buttons and text_url entities is
# MTProto-specific, so it belongs behind the boundary — RawMessage.text_for_extraction now
# carries the result.







async def recheck_status(client, conn, channel_id, target_identifier, account_id):
    """Composition root for `recheck_status`. The error translation is the whole of it."""
    target = target_identifier or channel_id

    async def check():
        try:
            entity = await client.get_entity(target)
        except errors.FloodWaitError as exc:
            raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
        except (errors.ChannelPrivateError, errors.UsernameNotOccupiedError,
                errors.UsernameInvalidError) as exc:
            raise ChannelGone(f"{type(exc).__name__}: {exc}",
                              error_name=type(exc).__name__) from exc
        except Exception as exc:
            raise PermanentCrawlError(f"status check failed for {target}: {exc}") from exc
        return status_of(entity, channel_id)

    return await check_status(repo=ResolutionRepository(conn), channel_id=channel_id,
                              check=check)


def followup_params(conn, task_id):
    """`followup_params` bound to a connection, for the callers not yet extracted."""
    return _followup_params(ResolutionRepository(conn), task_id)


async def resolve_entity(client, conn, task_id, target_identifier, account_id,
                        origin=frontier.DISCOVERED):
    """Composition root for `resolve_target`.

    What stays here is the pair of MTProto calls and the flood-wait translation. Which of the
    two to make is the use case's decision, so `ask_telegram` takes it as an argument rather
    than being chosen before the call. Each branch's database sequence is pinned by
    `tests/golden/resolve_entity.*.json`.
    """
    async def ask_telegram(is_invite, invite_hash):
        try:
            answer = (await client(CheckChatInviteRequest(invite_hash)) if is_invite
                      else await client.get_entity(target_identifier))
        except errors.FloodWaitError as exc:
            raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
        return classify_resolution(answer, is_invite=is_invite)

    await resolve_target(
        repo=ResolutionRepository(conn), seeds=SeedRegistry(conn),
        target_identifier=target_identifier, task_id=task_id, account_id=account_id,
        origin=origin, ask_telegram=ask_telegram, name_gate=name_gate.matches_niche)


# Forward sources already resolved this worker run — avoids re-calling get_chat() for a
# source that appears in many forwarded messages (was 1 API call per forwarded message).
_FWD_SOURCES_SEEN = set()



async def store_message_media(conn, source, msg, channel_id, store, run=None):
    """Composition root for `store_message_media`. Only the config flags stay here."""
    return await store_media(
        repo=CrawlHistoryRepository(conn), source=source, msg=msg, channel_id=channel_id,
        store=store, run=run,
        want_video=getattr(config, "DOWNLOAD_VIDEO", False),
        want_apk=getattr(config, "DOWNLOAD_APK", False))


async def handle_forward_source(client, conn, msg, src_id, account_id):
    """Composition root for `handle_forward_source`.

    `client` is unused and kept so the call in `fetch_history` and the existing tests read
    unchanged; the source comes off the message's own forward header, which is the point —
    `get_entity(src_id)` would spend a rate-limited resolve per forwarded channel.
    """
    async def get_chat():
        telethon_message = getattr(msg, "provider_handle", None) or msg
        return classify_resolution(await telethon_message.forward.get_chat(), is_invite=False)

    await forward_source(repo=CrawlHistoryRepository(conn), src_id=src_id,
                         account_id=account_id, get_chat=get_chat, name_gate=name_gate.matches_niche)


async def fetch_channel_admins(client, conn, entity, channel_id):
    """Composition root for `fetch_admins`. The participant call and its role types stay here."""
    async def get_admins():
        try:
            people = await client.get_participants(entity, filter=ChannelParticipantsAdmins())
        except Exception as exc:  # noqa: BLE001 - hidden lists are the norm, not a failure
            print(f"[admins] {channel_id}: not available ({type(exc).__name__})")
            return None
        out = []
        for user in people:
            try:
                creator = isinstance(getattr(user, "participant", None),
                                     ChannelParticipantCreator)
                display = " ".join(x for x in (getattr(user, "first_name", None),
                                               getattr(user, "last_name", None)) if x) or None
                out.append((user.id, getattr(user, "username", None), display,
                            "creator" if creator else "admin"))
            except Exception:  # noqa: BLE001 - one bad entry must not lose the rest
                continue
        return out

    await fetch_admins(repo=CrawlHistoryRepository(conn), channel_id=channel_id,
                       get_admins=get_admins)


async def fetch_channel_full(client, conn, entity, channel_id, already_fetched):
    """Composition root for `fetch_profile`. GetFullChannel is the only source of both fields."""
    async def get_full():
        try:
            full = await client(GetFullChannelRequest(entity))
        except errors.FloodWaitError as exc:
            # Translated, not re-raised raw. Telethon's error is not a RetryableCrawlError, so
            # leaving it untouched meant the pass could not tell a rate limit from any other
            # failure — no budget report, no backoff.
            raise FloodWait(exc.seconds + 1) from exc
        chat = getattr(full, "full_chat", None)
        about = (getattr(chat, "about", None) or "").strip() or None
        return about, getattr(chat, "participants_count", None)

    return await fetch_profile(repo=CrawlHistoryRepository(conn), channel_id=channel_id,
                               already_fetched=already_fetched, get_full=get_full)


async def join_channel(client, conn, task_id, channel_id, target_identifier, account_id):
    """Composition root for `join_target`. The two join requests and their errors stay here."""
    async def join(is_invite, invite_hash):
        try:
            result = (await client(ImportChatInviteRequest(invite_hash)) if is_invite
                      else await client(functions.channels.JoinChannelRequest(
                          channel=target_identifier)))
        except errors.FloodWaitError as exc:
            raise RetryableCrawlError("Telegram flood wait", exc.seconds + 1) from exc
        except errors.UserAlreadyParticipantError as exc:
            raise AlreadyJoined(str(exc)) from exc
        chat = result.chats[0] if getattr(result, "chats", None) else None
        return joined_channel(chat)

    await join_target(repo=ResolutionRepository(conn), task_id=task_id, channel_id=channel_id,
                      target_identifier=target_identifier, account_id=account_id, join=join)


async def fetch_history(client, conn, task_id, channel_id, account_id,
                       origin=frontier.DISCOVERED, run=DEFAULT_RUN):
    """Composition root for `CrawlChannelHistory`.

    The loop itself moved to `crawler.application.crawl.fetch_history`; what stays here is
    everything that needs a live Telethon client — the input peer, and the four steps bound
    below. The database sequence is pinned by `tests/golden/fetch_history.json`.
    """
    repo = CrawlHistoryRepository(conn)
    media_store = open_media_store()
    #: Filled by `connect`, read by the two helpers that run at the end of the pass. They need
    #: the entity, which cannot exist before the access_hash is read.
    peer = {}

    async def connect():
        """The MessageSource, built after the use case has stamped the crawl origin."""
        access_hash = repo.access_hash(channel_id, account_id)
        if not access_hash:
            try:
                peer["entity"] = await client.get_entity(channel_id)
            except Exception as exc:
                raise PermanentCrawlError(f"Could not get entity for {channel_id}: {exc}")
        else:
            peer["entity"] = InputPeerChannel(channel_id, access_hash)
        peer["source"] = TelethonMessageSource(
            client, lambda cid: access_hash, media_timeout=config.MEDIA_DOWNLOAD_TIMEOUT)
        return peer["source"]

    async def store_media(msg):
        await store_message_media(conn, peer["source"], msg, channel_id, media_store, run=run)

    async def forward_source(msg, src_id):
        await handle_forward_source(client, conn, msg, src_id, account_id)

    async def channel_full(already_fetched):
        return await fetch_channel_full(client, conn, peer["entity"], channel_id, already_fetched)

    async def channel_admins():
        await fetch_channel_admins(client, conn, peer["entity"], channel_id)

    await crawl_channel_history(
        repo=repo, connect=connect, ref=ChannelRef(channel_id=channel_id),
        task_id=task_id, channel_id=channel_id, account_id=account_id,
        media_store=media_store, origin=origin, run=run,
        default_limit=config.MESSAGES_PER_CHANNEL,
        fetch_full_channel=config.FETCH_FULL_CHANNEL,
        fetch_admins=config.FETCH_ADMINS,
        store_media=store_media, forward_source=forward_source,
        channel_full=channel_full, channel_admins=channel_admins,
        forward_sources_seen=_FWD_SOURCES_SEEN)




async def run_single_task(client, conn, session_name, account_id, task_id):
    """Composition root for `run_task`. Binds the four handlers to this client.

    References discovered here ARE promoted to resolve tasks by the caller (see `main`), which
    ticks the scheduler once this returns. Skipping that tick used to leave every link found
    by a re-fetch stranded: @agnesodds1's 3000-message re-fetch recorded 15 observations, five
    of them t.me links to live betting channels, and none were ever queued.
    """
    handlers = {
        "FETCH_HISTORY": lambda c: fetch_history(
            client, conn, c.task_id, c.channel_id, account_id, origin=c.origin),
        "RECHECK_STATUS": lambda c: recheck_status(
            client, conn, c.channel_id, c.target_identifier, account_id),
        "JOIN_CHANNEL": lambda c: join_channel(
            client, conn, c.task_id, c.channel_id, c.target_identifier, account_id),
        "RESOLVE_ENTITY": lambda c: resolve_entity(
            client, conn, c.task_id, c.target_identifier, account_id, origin=c.origin),
    }
    return await run_task(
        repo=TaskRunRepository(conn), session_name=session_name, account_id=account_id,
        task_id=task_id, handlers=handlers,
        default_retry_delay=config.RETRY_DELAY_SECONDS)


async def main(session_name, phone_number, run, task_id=None):
    # Bound before anything can fail, because the `finally` at the bottom reads it. A shutdown
    # during startup must not turn into a NameError on the way out.
    in_flight = None
    print(f"[{session_name}] Bound to run '{run}'.")
    schema.init_db(drop_first=False, run=run)

    # Use this account's own api_id/api_hash (falls back to .env) so numbers stay isolated.
    api_id, api_hash = account_manager.get_credentials(session_name)
    client = TelegramClient(account_manager.session_path(session_name), api_id, api_hash)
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
        with run_connection(run) as conn:
            conn.autocommit = True
            account_id = AccountRepository(conn).get_or_create(me.username or str(me.id), session_name)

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
                promoted = CrawlTaskRepository(conn).schedule_new_targets()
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
            judge = name_gate.name_judge()
            process_manager.write_worker_runtime(session_name, {
                "resolves_per_hour": resolve_cap,
                "invite_checks_per_hour": invite_cap,
                "name_gate": (config.NAME_GATE_MODEL if judge is not None else None),
                "started_at": time.time(),
                "run": run,
            })

            SeedRegistry(conn).load_into_observations()
            promoted = CrawlTaskRepository(conn).schedule_new_targets()  # promote seeds into resolve tasks
            print(f"[{session_name}] Scheduler queued {promoted} new target(s) from seeds.")

            def track(claimed_id):
                nonlocal in_flight
                in_flight = claimed_id

            handlers = {
                "RESOLVE_ENTITY": lambda c: resolve_entity(
                    client, conn, c.task_id, c.target_identifier, account_id, origin=c.origin),
                "JOIN_CHANNEL": lambda c: join_channel(
                    client, conn, c.task_id, c.channel_id, c.target_identifier, account_id),
                "FETCH_HISTORY": lambda c: fetch_history(
                    client, conn, c.task_id, c.channel_id, account_id, origin=c.origin),
                "RECHECK_STATUS": lambda c: recheck_status(
                    client, conn, c.channel_id, c.target_identifier, account_id),
            }
            await run_crawl_pass(
                repo=TaskRunRepository(conn), seeds=SeedRegistry(conn),
                session_name=session_name, account_id=account_id, handlers=handlers,
                resolve_cap=resolve_cap, invite_cap=invite_cap,
                max_channels=config.MAX_CHANNELS_PER_RUN,
                max_flood_sleep=config.MAX_FLOOD_SLEEP_SECONDS,
                default_retry_delay=config.RETRY_DELAY_SECONDS,
                request_delay=(getattr(config, "REQUEST_DELAY_MIN", 1.5),
                               getattr(config, "REQUEST_DELAY_MAX", 4.5)),
                sleep=asyncio.sleep,
                refresh_index=lambda: refresh_intel_index(conn, run),
                track=track)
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
            # **On a NEW connection, and that is the whole fix.** `with run_connection(run) as conn`
            # sits inside the `try`, so it unwinds *before* this `finally` runs and `conn` is
            # always closed by the time we get here. Every attempt failed with "connection
            # already closed" -- 33 of them, 0 successes -- and nothing noticed, because the
            # six-hour lease eventually recovered the task and the failure only ever showed as
            # a channel that could not be re-fetched until it did. `open_fetch_task` refuses a
            # channel with an open task, so each stop stranded whatever was mid-fetch for six
            # hours.
            try:
                with run_connection(run) as release_conn:
                    release_conn.autocommit = True
                    if CrawlTaskRepository(release_conn).release_claim(in_flight,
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
    parser.add_argument("--run", default=os.getenv("CRAWLER_RUN", DEFAULT_RUN),
                        help="Run / output folder this worker writes to (isolated dataset).")
    parser.add_argument("--task-id", type=int, default=None,
                        help="One-shot mode: run only this queued task, then exit. Used by the "
                             "Investigation page's on-demand re-fetch.")
    args = parser.parse_args()

    asyncio.run(main(args.session, args.phone, args.run, args.task_id))
