# `crawler/domain/entities/` — the nouns

These are immutable value objects. They are not database rows, and they are not an ORM.

| Module | Contents |
|---|---|
| `analyst.py` | The `Analyst`: a person who uses the tool. Each use case has an actor. |
| `message.py` | `RawMessage`, a crawled message. Also the profile of a channel, as plain values. |

## Why the objects are frozen

A value object that a caller can change is a value object that two callers can disagree
about. These objects travel from the Telegram adapter, through a use case, to a page. Each
step must see the same thing.

## `Analyst`

Each guarded use case starts with `require(actor, Action.X)`. The `actor` is an `Analyst`, or
it is `None`. `None` always gets a refusal.

The object holds the `analyst_id`, the `username` and the `role`. It does not hold the
password hash. The hash stays in the repository, where `credentials.py` can compare it.

## `RawMessage`

This is what the crawl reads, before any part of the system writes it to a table.

> **CAUTION: `RawMessage.text` and `text_for_extraction` are different, on purpose.**
> `text` is the evidence: what the channel published. `text_for_extraction` adds the URLs
> that are hidden in buttons and in `text_url` entities. If you keep the second form as
> evidence, you show an analyst a message that the channel never published.

Those hidden targets are not a curiosity. In three channels, the only WhatsApp number that a
person can reach exists only in the `href` of a `textUrl`.

> **CAUTION: An album caption is on one message only.** The other messages in the album have
> empty text. Code that counts "messages with text" must use `grouped_id`. Two gambling
> channels looked like they had zero messages because of this.
