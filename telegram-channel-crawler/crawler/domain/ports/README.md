# `crawler/domain/ports/` — what the domain needs from outside

A port says what the crawl needs, in the words of the domain. It does not name the technology
that gives it.

| Module | Contents |
|---|---|
| `message_source.py` | What the crawl needs from Telegram, written without the word Telegram. |
| `media_store.py` | What the crawl needs from the place where images live, written without a filesystem. |
| `name_judge.py` | Whether a channel's name is worth crawling, written without naming a model. |

These are `Protocol` classes. Python does not check them at run time. They are here so that a
reader can see the boundary, and so that a test can supply a simple fake.

## Why this matters

`adapters/telegram/telethon_source.py` is the only module that knows what MTProto is. It
gives back `RawMessage` values. Each other module receives a domain value.

The result is that a new stage in the pipeline — an OCR step, a classifier that uses an LLM —
can be a function over `RawMessage`. You can test it against messages that you build by hand.
You do not need Telegram, and you do not need a database.

`adapters/storage/filesystem.py` is the same idea for the media. The store keys a blob by its
content hash. Nothing keeps a path. This is why the `media/` directory can move to a NAS as
one unit.

> **CAUTION: A Telegram file reference expires.** Download the media **during** the crawl,
> from `RawMessage.provider_handle`. Do not keep a reference and use it later.

## The state of the pipeline

`fetch_history` in `presentation/cli/crawl_worker.py` still holds the main loop. The system does **not** have a
`CrawlChannelHistory` use case. What exists is this read boundary.

If you add a stage, write it as a function over `RawMessage`, test it against messages that
you build by hand, and call it from the loop. Do not put one more concern inside
`fetch_history`. That function already carries six.
