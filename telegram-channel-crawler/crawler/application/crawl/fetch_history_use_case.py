"""Read one channel's history: store the messages, extract what they name, score the channel.

Relocated from `worker.fetch_history` unchanged — the database sequence is pinned by
`tests/golden/fetch_history.json`. The four Telegram-touching steps arrive as bound callables
because they need a live client, which this layer may not hold.
"""

from crawler.domain.extraction import extractors
from crawler.domain.errors import ChannelPrivate, FloodWait, PermanentCrawlError
from crawler.domain.policy import fetch_window
from crawler.domain.policy import frontier
from crawler.domain.policy import progress as progress_policy


async def crawl_channel_history(
    *, repo, connect, ref, task_id, channel_id, account_id,
    media_store, origin=frontier.DISCOVERED, run=None,
    default_limit, fetch_full_channel, fetch_admins,
    store_media, forward_source, channel_full, channel_admins,
    forward_sources_seen,
):
    """Crawl `channel_id` and return None. Raises the domain crawl errors.

    `store_media(msg)`, `forward_source(msg, src_id)`, `channel_full(already_fetched)` and
    `channel_admins()` are supplied by the composition root with a client already bound.

    `connect()` returns the MessageSource and is awaited **after** the origin stamp, not
    before. It reads this account's access_hash and can fail — an account with no
    `channel_access` row cannot address the channel at all — and stamping first is what the
    inline loop did. Building it earlier means a channel whose peer cannot be built keeps a
    NULL `crawl_origin`, and since the stamp is a GREATEST, a seed that failed its first
    attempt could later be re-stamped at a lower tier than it was queued at.
    """
    # Stamp the tier on the channel before reading it. Everything this crawl discovers here
    # inherits from it (decayed by frontier.inherited_origin), which is what makes a seed's
    # neighbours get looked at next instead of joining the back of the queue.
    repo.record_crawl_origin(channel_id, origin)
    source = await connect()

    # What this pass is asked to read. `from_params` never raises: a task queued before
    # windows existed, or one hand-edited into nonsense, has to run as an ordinary fetch.
    params = repo.task_params(task_id)
    window = fetch_window.from_params(params, default_limit=default_limit)
    limit = window.limit
    if window.as_params() != {"limit": default_limit}:
        print(f"  [fetch_history] channel {channel_id}: {window.describe()}"
              + ("  [narrowed: the classifier will not be re-run]"
                 if not window.is_representative else ""))
    repo.record_progress(task_id, progress_policy.report(
        progress_policy.FETCHING, done=0, total=limit, note=window.describe()))

    message_texts = []
    media_count = 0
    channel_extracted_domains = set()

    read_count = 0
    stopped_early = False
    try:
        async for msg in source.iter_messages(ref, limit, window=window):
            # Counted before the filter. Telegram sent this message whether or not the window
            # keeps it, so it is what the pass has actually got through — a progress line
            # counting only survivors would read as a stall.
            read_count += 1
            if progress_policy.should_report(read_count):
                # Checked on the same round trip as the progress write rather than on every
                # message, so a stop costs nothing extra.
                if repo.stop_requested(task_id):
                    stopped_early = True
                    repo.record_progress(task_id, progress_policy.report(
                        progress_policy.FETCHING, done=read_count, total=limit,
                        note=f"stopped after {read_count} messages"))
                    break
                repo.record_progress(task_id, progress_policy.report(
                    progress_policy.FETCHING, done=read_count, total=limit,
                    note=(f"{len(message_texts)} kept, {media_count} with an attachment"
                          if window.is_narrowed
                          else f"{media_count} with an attachment")))

            # The caller-side half of the filtering. Telegram has no "no attachment" filter.
            if not window.accepts(has_text=bool(msg.text), has_media=msg.has_media):
                continue

            message_texts.append(msg.text)
            if msg.has_media:
                media_count += 1

            # The visible text is stored and searched as-is; extraction runs over
            # `text_for_extraction`, which appends the URLs hidden in buttons and text_url
            # entities so button invites, redirect domains and bot referrals are caught.
            enriched_t = msg.text_for_extraction

            repo.record_message(channel_id, msg.message_id, msg.date, msg.text, msg.has_media)
            repo.record_raw(channel_id, msg.message_id, msg.raw)

            # The speed lever, and the only control that changes how long a fetch takes rather
            # than what it returns. Messages arrive a hundred at a time; files arrive one at a
            # time. Nothing here biases the classifier, which is why it does not suppress
            # re-scoring.
            if msg.has_media and media_store is not None and window.download_media:
                try:
                    await store_media(msg)
                except FloodWait:
                    # The one failure worth abandoning the channel for: pressing on would spend
                    # the account's remaining budget earning a longer wait.
                    raise
                except Exception as exc:  # noqa: BLE001
                    # Media is an enrichment; the message itself was stored above. Letting this
                    # escape marked the whole FETCH_HISTORY retryable — and unknown errors are
                    # retryable by design — so one sticker stopped the entire queue.
                    print(f"      [media] skipped msg {msg.message_id}: {exc}")

            # `msg.raw` is Telethon's own `to_dict()`, so its entity list is exactly the shape
            # stored in raw_messages — the crawl and the backfill read phone spans the same way.
            entities = extractors.extract_entities(
                enriched_t, entities=(msg.raw or {}).get("entities") or ())
            channel_extracted_domains.update(entities.get("domains", []))
            repo.record_entities(channel_id, msg.message_id, entities)

            # Is this message naming a successor channel? Recorded so the scheduler can promote
            # that target immediately — a successor is normally named once and would otherwise
            # be deferred for lack of corroboration until the ban has already happened.
            for promo in extractors.detect_promotion_context(enriched_t):
                repo.record_promotion(channel_id, msg.message_id, promo, msg.date)

            for obs_type, identifier, edge_type in extractors.extract_refs(enriched_t):
                # Bots are shared infrastructure, not channels to crawl.
                if obs_type == "PUBLIC_USERNAME" and extractors.is_bot_username(identifier):
                    repo.record_bot(channel_id, identifier)
                    repo.add_edge(channel_id, f"bot:{identifier}", None, "bot",
                                  msg.message_id, msg.date)
                    continue
                repo.record_observation(obs_type, identifier, from_channel=channel_id)
                repo.add_edge(channel_id, identifier, None, edge_type, msg.message_id, msg.date)

            # Forward source: the channel id came off the message header, no API call.
            if msg.is_forward:
                src_id = msg.forwarded_from_channel_id
                repo.add_edge(channel_id, f"channel:{src_id}", src_id, "forward",
                              msg.message_id, msg.date)
                # Resolve + queue the source only once per run (dedups the expensive get_chat).
                if src_id not in forward_sources_seen:
                    forward_sources_seen.add(src_id)
                    await forward_source(msg, src_id)
    except ChannelPrivate:
        # Can't read without joining. Route to a JOIN task instead of retrying a read that can
        # only keep failing.
        uname = repo.username(channel_id)
        repo.set_access_capability(channel_id, account_id, "JOIN_REQUIRED")
        if uname:
            repo.queue_join(channel_id, uname)
            raise PermanentCrawlError("channel is private; queued JOIN_CHANNEL")
        raise PermanentCrawlError("channel is private and has no public username to join")

    if stopped_early:
        # Not narrowing: this window carried no search/media/content filter, so the messages it
        # did read are an unbiased prefix of the history.
        print(f"[{channel_id}] Stopped by request after {read_count} messages read "
              f"({len(message_texts)} kept). Scored normally below.")

    row = repo.metadata(channel_id)
    title = row[0] or "" if row else ""
    username = row[1] or "" if row else ""
    desc = row[2] or "" if row else ""
    is_broadcast = row[3] if row else None
    restricted = row[4] if row else False
    restriction_reason = row[5] if row else None
    full_fetched_at = row[6] if row else None

    # A restricted channel hands a blocked account an empty history with NO error. Marking that
    # DONE makes a censored channel look like an empty one.
    if restricted and not message_texts:
        repo.set_status(channel_id, "RESTRICTED")
        print(f"[{channel_id}] RESTRICTED — no messages readable by this account: {restriction_reason}")
        return

    # Subscriber count + bio. Runs before the classifier because the bio is part of its input.
    if fetch_full_channel:
        full_desc = await channel_full(full_fetched_at is not None)
        if full_desc:
            desc = full_desc

    # Best-effort: most broadcast channels hide their admin list, so skip the call there.
    if fetch_admins and not is_broadcast:
        await channel_admins()

    repo.set_status(channel_id, "DONE")

    # **A narrowed fetch does not re-score the channel**, or a channel would get safer the more
    # precisely an analyst looked at it. The second half needs a fact the window cannot supply:
    # a pass that read nothing would hand the classifier an empty list, which scores 0/100 and
    # erases a real verdict. See `fetch_window.may_rescore`.
    stored_count = repo.count_messages(channel_id)
    if fetch_window.may_rescore(window, messages_read=len(message_texts),
                                messages_stored=stored_count):
        repo.record_progress(task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"{len(message_texts)} messages"))
        language, risk, result, reasons, india = extractors.analyze_channel(
            title, username, desc, message_texts, media_count, list(channel_extracted_domains))
        repo.record_classification(channel_id, language, risk, result, reasons, india)
    elif not window.is_representative:
        print(f"[{channel_id}] Narrowed fetch ({window.describe()}) — {len(message_texts)} "
              f"messages stored, classifier NOT re-run. Press 'Re-scan stored messages' to "
              f"fold them into the score from the full history.")
        repo.record_progress(task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"{len(message_texts)} kept; narrowed fetch, not re-scored"))
    else:
        # Read nothing, but the channel already holds evidence. Says which kind of nothing it
        # got, because "no new messages" and "this channel is empty" are different findings.
        print(f"[{channel_id}] Read 0 messages ({window.describe()}) but {stored_count} are "
              f"already stored — verdict left as it was rather than reset to 0/100. Press "
              f"'Re-scan stored messages' to score the stored history.")
        repo.record_progress(task_id, progress_policy.report(
            progress_policy.SCORING, done=read_count, total=limit,
            note=f"0 read, {stored_count} already stored; verdict kept, not re-scored"))
