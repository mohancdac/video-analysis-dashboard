# `crawler/adapters/telegram/` — the Telegram boundary

| Module | Contents |
|---|---|
| `account_manager.py` | The account roster (`accounts.json`), the per-account rate limits, and the interactive login. `session_path()` is the one definition of where a `.session` file lives. |
| `telethon_source.py` | A `MessageSource` over Telethon. |

**This is the only module in the system that knows what MTProto is.** It gives back
`RawMessage` values, which are plain domain objects. Each other module receives those values.

The port is `domain/ports/message_source.py`. It says what the crawl needs, without the word
Telegram.

## What this module also does

It translates the exceptions of Telethon into the words of the domain:
`PermanentCrawlError`, `RetryableCrawlError`, `FloodWait` and `ChannelPrivate`. The scheduler
reads only those.

> **CAUTION: An unknown error is retryable, not permanent.** Fail closed in the safe
> direction. If you make the other choice, the crawl abandons channels quietly.

## Rules that experience made necessary

### An `access_hash` belongs to one account

The hash that account A holds for a channel has no meaning for account B. It causes a
`ChannelInvalidError`, which reads like a channel that is gone.

Each query against `channel_access` must have the `account_id` in it. This also means that
**an account can only fetch the channels that it resolved itself**. This is why the
throughput of each account is so different.

### A file reference expires

Download the media **during** the crawl, from `RawMessage.provider_handle`. Do not keep a
reference and use it later. The reference will not work.

### An `InputPeerChannel` carries no restriction data

`fetch_history` builds an `InputPeerChannel` when the account already holds an `access_hash`.
That object has no restriction field at all. This is why a channel that Telegram banned
*after* its first resolve looked correct for an unlimited time.

`RECHECK_STATUS` is a separate task type for this. It cannot use `RESOLVE_ENTITY`, because
`create_resolve_task_if_new` refuses any identifier that already resolves to a known channel.
That refusal is what stops an endless resolve-to-fetch loop.

The system records the restriction on **both** results. A restriction can end, and a one-way
flag would keep a channel on the banned list after the channel came back.

### `GetFullChannel` is a separate call

The Channel object that a resolve returns has neither the bio nor the member count. The
classifier needs the description. Without that call, each risk score was quietly worse.

`full_fetched_at` records the attempt. "The description is NULL" cannot say if the system
ever asked, because many channels have no bio at all.
