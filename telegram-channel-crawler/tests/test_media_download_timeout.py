"""A stalled attachment must not be able to stop a worker.

Telethon retries a stalled transfer internally and `download_media` carries no deadline of its
own, so a file server that accepts the connection and then goes quiet blocks the coroutine
indefinitely. That is what wedged three workers here for up to ten and a half hours each, and
what makes it dangerous is how quiet it is: the process stays alive, `get_worker_status` keeps
reporting `running: True`, the task stays CLAIMED so its channel cannot be re-queued, and the
only evidence anywhere is `progress.done` no longer advancing.

These tests drive the adapter against a client that never returns.
"""

import asyncio

import pytest

from crawler.adapters.telegram.telethon_source import TelethonMessageSource


class StalledClient:
    """A file server that accepts the request and then says nothing, for ever."""

    def __init__(self):
        self.started = 0

    async def download_media(self, handle, file=None):
        self.started += 1
        await asyncio.Event().wait()      # never set


class SlowClient:
    """Slow, but moving. Must NOT be cut off — the timeout bounds a dead transfer."""

    def __init__(self, seconds):
        self._seconds = seconds

    async def download_media(self, handle, file=None):
        await asyncio.sleep(self._seconds)
        return b"payload"


def test_a_stalled_transfer_gives_up_instead_of_blocking_for_ever():
    client = StalledClient()
    source = TelethonMessageSource(client, media_timeout=0.05)

    async def run():
        return await source.download_media(object())

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(asyncio.wait_for(run(), timeout=5))
    assert client.started == 1


def test_the_timeout_is_raised_and_not_swallowed_into_none():
    """A None would be counted as an empty attachment and logged by nobody.

    The caller prints an exception against the message id and carries on to the next
    attachment, so a stalled file costs one line in the log rather than the rest of the
    channel. Returning None instead would restore the silence this whole change is about.
    """
    source = TelethonMessageSource(StalledClient(), media_timeout=0.05)

    async def run():
        return await source.download_media(object())

    with pytest.raises(asyncio.TimeoutError):
        asyncio.run(run())


def test_a_slow_but_moving_transfer_is_not_cut_off():
    """The ceiling is 100MB for an APK and a slow link legitimately needs minutes."""
    source = TelethonMessageSource(SlowClient(0.05), media_timeout=5)

    async def run():
        return await source.download_media(object())

    assert asyncio.run(run()) == b"payload"


def test_the_worker_supplies_the_timeout_from_config():
    """An adapter reaching for global configuration cannot be tested against a stalled
    server without editing a file, so the composition root passes it in."""
    from pathlib import Path
    worker = (Path(__file__).resolve().parents[1] / "crawler" / "presentation" / "cli" / "crawl_worker.py").read_text()
    assert "media_timeout=config.MEDIA_DOWNLOAD_TIMEOUT" in worker

    import config
    assert config.MEDIA_DOWNLOAD_TIMEOUT > 0
