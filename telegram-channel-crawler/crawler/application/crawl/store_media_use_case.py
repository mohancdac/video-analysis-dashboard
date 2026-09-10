"""Download a message's attachment, store it by content hash, link it to the message.

Relocated from `worker.store_message_media` unchanged — pinned by
`tests/golden/store_media.*.json`. Everything is best-effort except a flood wait: a channel's
history is worth more than any one image.
"""

from crawler.domain.errors import FloodWait
from crawler.domain.policy import media as policy_media


async def store_message_media(*, repo, source, msg, channel_id, store, run=None,
                              want_video=False, want_apk=False):
    """Store `msg`'s attachment and return its content hash, or None.

    **This has to happen during the crawl.** Telegram file references expire within the hour,
    so the bytes can only be fetched through the live message that produced them. There is no
    download-it-later version of this.
    """
    wanted, _why = policy_media.should_download(
        msg.media_kind, msg.media_size, msg.media_mime,
        file_name=msg.media_file_name, want_video=want_video, want_apk=want_apk)
    if not wanted:
        return None

    # Fast path: a file id already resolved to a hash means these bytes are held and the
    # transfer can be skipped. Operators repost one creative across every channel they run.
    known = repo.sha_for_file_id(msg.media_file_id)
    if known:
        repo.record_media(channel_id, msg.message_id, known, None, None, None,
                          grouped_id=msg.grouped_id, reuse=True, run=run)
        return known

    try:
        # The ceiling has to match the one `should_download` approved against, or an APK it
        # accepted at 60MB arrives truncated at the image limit — a partial file whose hash is
        # stable, plausible and wrong.
        cap = (policy_media.APK_MAX_BYTES
               if policy_media.looks_like_apk(msg.media_file_name, msg.media_mime)
               else policy_media.MAX_BYTES)
        data = await source.download_media(msg, max_bytes=cap)
    except FloodWait:
        # The caller backs the whole channel off rather than hammering through the rest of its
        # media and earning a longer wait.
        raise
    except Exception as exc:  # noqa: BLE001 - best-effort by design
        # `!r`, not `{exc}`: `asyncio.TimeoutError` stringifies to the empty string, so the
        # plain form named the one failure that matters most here with nothing at all.
        print(f"      [media] download failed for msg {msg.message_id}: {exc!r}")
        return None

    if not data:
        return None

    obj = store.put(data)
    eligible, skip_reason = obj.ocr_eligible()
    repo.record_media(channel_id, msg.message_id, obj.sha256, obj.size, obj.format, obj.mime,
                      grouped_id=msg.grouped_id,
                      skip_reason=None if eligible else skip_reason, run=run)
    repo.remember_file_id(msg.media_file_id, obj.sha256)
    return obj.sha256
