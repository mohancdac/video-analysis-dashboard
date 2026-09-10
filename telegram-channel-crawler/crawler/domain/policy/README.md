# `crawler/domain/policy/` — the rules that decide things

Each module here is a set of pure functions. A function takes everything that it needs as an
argument, and it gives an answer. It reads no database, no clock and no configuration file.

This is the part of the system that is worth an argument. If two persons disagree about how
the crawler must behave, the disagreement is about one of these files.

## The modules

| Module | Question that it answers |
|---|---|
| `permissions.py` | Who can do what. |
| `frontier.py` | Which references are worth the API budget, and in which order. |
| `risk.py` | Whose verdict wins when an analyst disagrees with the classifier. |
| `bans.py` | Which channels Telegram removed, why, and if a channel is still live. |
| `selectors.py` | What counts as the same identifier, across each source. |
| `search.py` | How a free-text search is bounded, put in tiers and ranked. |
| `media.py` | How to identify, name and judge a downloaded file. |
| `crawl_limits.py` | Which values the crawl knobs can have. |
| `credentials.py` | How to hash a password, and when to lock an account out. |
| `sessions.py` | How a sign-in survives a refresh of the browser. |
| `claims.py` | When a claimed task is abandoned. |
| `ocr_queue.py` | When to give out, take back, retry or stop an OCR task. |

## The rules that experience made necessary

### Permissions fail closed

A role that the system does not know gets no permissions. **A new `Action` is for the admin
only** until you put it in `_ANALYST_ACTIONS`. To forget to give a capability is a support
request. To forget to hold one back is an incident.

### The frontier decides. The adapter only collects.

`schedule_new_targets` in `crawl_task_repository.py` runs the query and gives the facts to
`frontier.decide`.
The gate was in the SQL before. It is now in the policy, because one authority is better than
two that become different.

- **A single `@mention` waits.** One high-risk channel that trades handles made 35 useless
  targets by itself. A `t.me` link is a deliberate share, so a link goes into the queue at
  once.
- **A public handle is better than a private invite.** An invite needs `CheckChatInvite`.
  That call causes the most bans, and it started each multi-hour flood in the log.
- **The origin decays with each hop.** A seed keeps its priority for approximately four hops.
  After that, the neighbourhood of the seed is ordinary crawl work. Full inheritance would
  make everything an `ADMIN_SEED`, and then the tier would separate nothing.

### The verdict of an analyst must reach each reader

`risk.py` is the answer to a bug that lasted a long time. `set_risk` writes to
`manual_classifier_result` and `manual_risk_score`. It does **not** write to
`classifier_result` and `risk_score`, because `reclassify_run` replaces those from the stored
evidence. An override in those columns disappears the next time a person presses re-scan.

This puts the work on the reader, and for a period only one reader did that work. There are
now two methods and no third:

- `risk.applied(row)`, for code that holds a dictionary.
- The `effective_risk_score` and `effective_classifier_result` columns, for code that holds a
  query. Postgres computes them, so no query can write the `COALESCE` in a different way.

**The provenance goes with the value, always.** A score that a person set and a score that a
model computed are different claims. These documents go to other persons.

### A ban is a disposition, not a risk level

`bans.py` reads `restriction_reason` from Telegram. It gets a category (`law`, `terms`,
`appleterms`, `copyright`, `porn`) and a jurisdiction. **The score does not increase.** A ban
is a result. To invent a number for a channel that is already gone puts that channel on the
scale of the classifier.

The value is **derived, never written**. `frontier.GAMBLING_CLASSES` controls the expansion
of the crawl with `classifier_result`. One restricted channel is also High Risk (Gambling) at
85. To give it a new label would stop the crawl at its references.

> **CAUTION: `bans.status()` reports `unchecked`, not `live`, when no person has looked.** A
> restricted channel gives an empty history and no error, so a clean crawl proves less than
> it looks like it proves.

### The same identifier must normalise in the same way on both sides

`selectors.py` holds the join key rules. A selector that normalises in two ways gives a
lookup that returns nothing, and that looks the same as an honest miss.

The case folds for handles and domains. **It does not fold** for base58 wallets, because the
folded string is no longer a usable address. It does not fold for a URL query string, because
`?ref=AbC` and `?ref=abc` are two different affiliates.

### A search must not show a substring hit as an exact hit

`search.py` puts the results in tiers: `exact` > `subdomain` > `contains` > `message_text`.
The tier is part of the finding. A person quotes one of these in a report. A selector that
matches at two tiers keeps the stronger tier.

**Free text that reaches a `LIKE` must have an escape.** `%` and `_` are wildcards, so `100%`
matches each value that starts with `100`, and no person sees that it did. Use
`search.escape_like` together with `ESCAPE '\'`.

### Trust the declared metadata for the cost. Trust the bytes for the name.

`media.py` holds this split. A channel that declares `image/png` for a 20 MB video wastes one
download, and the system still identifies the file correctly. To trust the declaration for a
filename is how a prepared attachment selects its own path on the disk.

Telegram does not declare an APK as an APK. Across the full corpus, zero attachments carry
`application/vnd.android.package-archive`. Detection uses the filename, and this is safe only
because the filename decides if the system spends the bandwidth. It never decides what a file
*is*. The format comes from the bytes.

### A narrow read must not give a channel a new score

`fetch_window.py` says what one fetch reads: a count or the full history, a direction, a date
or a message-id window, a search word, one media type, text posts or attachments, and if the
system downloads the files.

`fetch_history` ends when it runs the classifier on the messages that it read, and writes the
result to `channels`. This is correct for a usual pass, which reads the newest N messages of
all types. It is wrong for a filtered pass. A search word or a media type gives a sample that
is not the channel, and to score that sample replaces a result from the full history with a
result from forty pictures. **The channel becomes safer each time that a person looks at it
more closely.** `is_representative` is the rule. The worker obeys it, and it does not decide
again.

`download_media` is **not** a narrow read, and this difference is important. To skip the
transfers changes which bytes the system keeps. It does not change which messages the system
reads. The text, the indicators, the edges and the media count stay the same, and these are
all of the input to the classifier. To call it a narrow read would stop the score on a pass
that has no bias.

### Three filters, three different mechanisms

Do not confuse them. A person can pay for a filter that saves no time.

| Filter | Where it operates | The cost |
|---|---|---|
| `media` (photos, files, links…) | Telegram, with `InputMessagesFilter` | Less. The server sends less. |
| `content` (text posts / attachments) | Here, while the system reads | The same as to read all. See below. |
| `download_media` | Here, on each attachment | **Much less time.** This is the speed control. |

Telegram has no filter for "no attachment". Each `InputMessagesFilter` is a positive media
type. Thus a text-only read costs the same as a read of all messages, because Telegram sends
all of the messages in the two conditions. `stop_date` has the same shape: Telegram accepts one
date offset and has no lower limit, thus the far end of a date range is ours.

Messages arrive one hundred at a time. Files arrive one at a time. This is why
`download_media` is the control that changes hours into minutes on a channel with much media.
A measurement on 2026-08-11, on a channel where 2,118 of 2,120 posts carry an attachment: 150
messages took **132 seconds** with the downloads and **2.3 seconds** without them. This is
**58 times** faster.
What it loses is small and the page says it: no OCR, no image hash for the reverse lookup, and
no APK. To collect them later, the system must read the messages again, because a Telegram
file reference expires.

### "Read all" is a decision, not a number

`limit=None` means the full history. Only `build(everything=True)` can make it. An empty box,
an `int()` that fails, and a key that is absent all give None, and only one of these intended
to spend an account on one hundred thousand messages. A number that a person types keeps its
limit of `MAX_REFETCH_MESSAGES`, because a typing error must have a limit.

### A queue row says how far it is, and one clock measures the silence

`progress.py` gives the stages that a task moves through, and refuses three statements that
the usual code makes by accident:

* **A bar with no denominator.** `fraction` is None when the total is not known. A resolve has
  no total. A bar that goes to an invented 100% and stops says that the work is complete.
* **"Claimed" is not "running".** A worker sets a task to CLAIMED before it does work. A
  process that stops between the two leaves a row that looks busy forever.
* **Silence is not progress.** After `STALE_AFTER_SECONDS` with no report, the page says how
  long the task has been quiet. It does not keep the last count on the screen as if it is
  current.

`progress_at` comes from the clock of the **database**, never from the payload. Three workers
have three clocks, and "no report for four minutes" is exactly the statement that must not come
from the machine that stopped.

### "Only messages with text" keeps a captioned image

`CONTENT_TEXT` selects on **having text**. It does not select on having no attachment. This is
the reading that an analyst means: on these channels, the caption of a promotional image is
frequently the only location of a UPI id or a domain. To remove the message to avoid the
picture would remove the evidence to avoid the cost.

To avoid the cost, use `download_media`. The two controls operate together: keep each message
that has readable text, and download no files.

A message with no text at all is still removed — an album sibling, or a photo with no caption.
These are attachments with nothing to read.

### Message ids are int32

`MAX_MESSAGE_ID` is 2,147,483,647. A larger number is not "no limit". The request fails when
Telethon puts it into bytes, in the worker, long after the page accepted it.

### An analyst's request is stronger than the skip-list

`resolved_non_channels` tells the crawl "do not spend one more resolve on this". It must stay
final **for the scheduler**: the endless CheckChatInvite loop that it stopped is the cause of
each flood wait of many hours in the logs.

A launch from the Investigation page is different. A person typed the target. That is the
strongest signal that the system receives, and one request is not a loop. Thus a launch removes
the entry and continues, with no confirmation.

This is also necessary, because a wrong entry had no way back. One bad resolve wrote `dead`
against a channel that is alive, and then no page could queue it and no page could say why.

`SETTLED_REASONS` gives each kind its own words. The launch reports what the crawl had decided
before — "it resolved to a bot in July" is useful to know before you wait for the same answer —
but it does not stop the work.
