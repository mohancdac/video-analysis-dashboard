# Telegram Channel Crawler and Investigation Console

A crawler and an investigation console for **CDAC**. The system maps the networks of illegal
gambling and betting channels on Telegram that aim at India.

The output is evidence. Analysts write reports from it, and other persons receive those
reports. This controls many of the decisions in the code. A stale export, or an audit record
that names the wrong person, is worse here than a crash.

> **This documentation uses ASD-STE100 Simplified Technical English.** Sentences are short.
> The text uses the active voice. Each folder has its own `README.md` that tells you what the
> folder does.

---

## 1. What the system does

The crawler walks a directed graph.

- A **node** is a Telegram channel.
- An **edge** is a reference from one channel to another. A reference is a forward, an
  `@mention`, a `t.me` link, or a private invite.

The crawl starts at the seed channels. For each channel, the crawler does these steps:

1. Read the recent messages.
2. Extract each reference to a different channel.
3. Extract the indicators: websites, URLs, crypto wallets, UPI IDs, phone numbers, e-mails.
4. Download the images and other media.
5. Give the channel a risk score.
6. Put the references that are worth a crawl into the queue.

An analyst then opens the console. The analyst reads the evidence, corrects the risk score if
the classifier is wrong, and makes a PDF or Word report.

**There is one dataset.** The system had one schema for each run. All of them are now merged
into `public`. The `run` parameter is still in the code, but it always has the value
`default`.

---

## 2. Quick start

The tools are in `.venv/`. This environment is not active by default. Put the path before
each command.

```bash
# The console, for development
.venv/bin/streamlit run app.py

# The console, as it is installed on the host. See deploy/README.md.
sudo systemctl restart telegram-crawler-ui
journalctl -u telegram-crawler-ui -f        # the tracebacks go here, not to the browser

# A crawl worker
.venv/bin/python worker.py --session <name> --run default

# One task only, then exit
.venv/bin/python worker.py --session <name> --run default --task-id N

# The tests and the architecture rules
.venv/bin/pytest         # 1351 tests, about 10 seconds
.venv/bin/lint-imports   # five contracts. These must stay green.

# The first admin account. This command refuses to run a second time.
.venv/bin/python -m crawler.presentation.cli.bootstrap_admin --username <name>
```

To install the development tools, use `pip install -r requirements-dev.txt`. This gives you
`pytest`, `import-linter` and `pyflakes`.

> **CAUTION: Streamlit keeps the imported modules in a cache.** If you add a view, or if you
> change `nav.py`, you must restart the process. A rerun is not sufficient. The workers also
> read their configuration one time, at start. Restart a worker after a change to the code or
> to a tunable value.

---

## 3. Architecture

The code has four layers. **An inner layer knows nothing about an outer layer.**

```
presentation   The Streamlit views, the OCR pull API, the CLI entry points
adapters       The Postgres repositories, Telethon, the media store, the PDF renderer
application    The use cases. There is one module for each thing the system does.
domain         The entities, the extraction, the classification, the policy   (stdlib only)
```

Python cannot make this rule true. Nothing stops a domain module from an import of
`psycopg2`. **`.importlinter` does this check instead, and `lint-imports` must stay green.**

The five contracts are:

| # | Contract |
|---|---|
| 1 | The layers point inward. |
| 2 | `crawler.domain` imports the standard library and nothing else. |
| 3 | `crawler.application` does no input or output. It receives repositories. It does not open a connection. |
| 4 | `crawler.domain` and `crawler.application` must not import the flat modules (`db_pg`, `config`, `worker`). The adapters and the presentation layer can import them. |
| 5 | The OCR desktop client is independent. It must not import the remainder of the system. |

If a contract fails, the layers are wrong. The contract is not wrong.

### Where to read more

| Folder | Contents |
|---|---|
| [`crawler/`](crawler/) | The layered package. Read this `README` first. |
| [`crawler/domain/`](crawler/domain/) | The rules and the values. No database, no Telegram. |
| [`crawler/application/`](crawler/application/) | The use cases. Each guarded operation is here. |
| [`crawler/adapters/`](crawler/adapters/) | Postgres, Telethon, the disk, the renderers. |
| [`crawler/presentation/`](crawler/presentation/) | The Streamlit pages, the OCR API, the CLI. |
| [`tests/`](tests/) | 1351 tests. Most of them need no database. |
| [`scripts/`](scripts/) | The backfills. Each one has a `--dry-run` option. |
| [`deploy/`](deploy/) | The systemd units, nginx, and the certificate. |
| [`ocr_client/`](ocr_client/) | The desktop client that reads the images. |
| [`docs/`](docs/) | The design notes. |

---

## 4. The migration is not complete, and this is on purpose

The layered package is real. But `db_pg.py` (2,398 lines) and the three large views are still
the authority for everything that is not yet moved.

**The rule is: convert when you have a reason.** When you touch a page, or a `db_pg`
function, for real work, move that part behind an adapter as you do the work. **Do not do the
remainder of the split as a project.** It is a large move of code with no change to the
behaviour. It is also the change most likely to put a quiet bug into code that is correct
today. The contracts keep the core clean while the remainder waits.

Some adapters send the work to `db_pg` on purpose. They do not write the logic a second time:

- `SeedRepository` sends the work to `create_resolve_task_if_new`.
- `InvestigationRepository` sends the work to `request_refetch`.
- `application/reclassify.py` sends the work to `db_pg.reclassify_run`.

These functions hold rules that the crawler needs, such as the task priority and the check
for a duplicate fetch. Two copies of a rule become different with time.

---

## 5. The console

There are six pages. The role of the analyst controls which pages the analyst can open.

| Page | Purpose | Who can open it |
|---|---|---|
| **Dashboard** | All channels, in risk bands. Also the banned channels and the network graph. | Analyst, admin |
| **Investigation** | The full case file for one channel. A person reads a channel from Telegram here, and files reports. | Analyst, admin |
| **Reverse Lookup** | Put in any string. Get each thing the corpus holds about it. | Analyst, admin |
| **Seeds** | What a person told the crawler to look at, and the result. | Admin |
| **Control Center** | The workers, the queue, the accounts, the OCR desktops, the tunable values. | Admin |
| **Analysts** | The logins. Create an account, change a role, reset a password. | Admin |

### To read one channel from Telegram

The Investigation page has a panel that reads a channel that a person names. The channel does
not have to be in the dataset. If Telegram must identify it first, the panel puts a resolve in
the queue, and the fetch follows automatically with the same settings.

| Control | What it does |
|---|---|
| How many messages | A count with a limit of 3,000, **or** the full history |
| Read from | Newest first, or oldest first |
| What to keep | All, text posts only, or posts with an attachment only |
| Do not download attachments | **The speed control.** Read each message, keep no file |
| Dates | Start before a date, and stop at a date |
| Message ids | Only after an id, and only before an id |
| Containing this text | Telegram searches the channel |
| Only this kind | Photos, files, links, videos, voice, audio, GIFs, or pinned |
| Run it as | Any crawler, or one that the analyst names |

The panel shows the plan in words before the person starts it, and shows the progress while it
runs: the stage, a count, and the account that took the job.

Two rules that the panel obeys, and states:

* **A narrow read does not give the channel a new score.** A search word or a media type gives
  a sample that is not the channel. To score it would make the channel look safer because a
  person looked at it more closely. The messages become evidence; the score does not move.
  Press **Re-scan stored messages** to put them into the score from the full history.
* **To skip the attachments does not change which messages the system reads.** Only the files
  are absent. Thus the score does move. Messages arrive one hundred at a time and files arrive
  one at a time, so this is the control that changes hours into minutes. Measured on a channel
  where 2,118 of 2,120 posts carry an attachment: 150 messages took **132 s** with the
  downloads and **2.3 s** without them, which is **58 times** faster. What it loses: no OCR,
  no image search, no APK.

**Authorization is in the use case. It is never in the view.** To hide a page from an analyst
is navigation only. The function is still possible to import, and the next view that a person
writes will not know that it must ask. `require(actor, Action.X)` is the first line of the use
case. It protects each caller. `nav.specs_for()` hides what the system refuses anyway. This is
a courtesy to the user, not a control.

---

## 6. Where the data is

### The Postgres schemas

| Schema | Contents |
|---|---|
| `public` | The dataset: channels, messages, references, indicators, the crawl queue. |
| `registry` | The analysts, the sign-in sessions, the audit log. |
| `intel` | The search index. Selectors, entities and observations, joined on the selector. |
| `media` | One row for each blob, keyed by the content hash. Also the OCR state. |
| `crawl` | `seeds`, the permanent seed registry. |

The last four schemas are global. They are not one schema for each run, and this is on
purpose. The text in an image does not change with the crawl that found the image.

### The directories on the disk

Git does not track these directories. They are data, not code.

| Directory | Contents |
|---|---|
| `media/` | The downloaded images and files, addressed by content. This directory can become large. Move it to a NAS as one unit. Nothing keeps a path, only the hash. |
| `run/` | The runtime state of each worker, as JSON. The Control Center reads it. |
| `outputs/` | The graph exports and the CSV files. |
| `tmp/` | Scratch space. |

> **WARNING: `media/` holds evidence.** Do not push it to a remote repository. In a
> law-enforcement context, this material must stay on the box or on the NAS.

### The size of the dataset

These figures come from the run `default` on 2026-08-10. **A crawl was active, so each number
moves.** Use the Control Center for the live count. The figures are here to give you the
order of magnitude, and to show which parts of the system are large.

| | |
|---|---|
| channels known / crawled | 5,494 / 2,609 |
| messages kept as evidence | 549,246 |
| high risk (the Dashboard band, 60 or more) | 221 |
| aimed at India | 136 |
| restricted by Telegram | 77 |
| queue | 3,242 PENDING, 4,070 DONE, 357 FAILED |
| `intel` index | 349,703 selectors, 426,138 observations |
| blobs on the disk | 120,226 |
| seeds | 277 |

**About 92% of the crawl budget goes to channels that are not relevant.** Of the crawled
channels, 52% are Low Risk or Clean and 33% are crypto without gambling. Only 8% are High
Risk (Gambling).

Compare any plan for a new analysis page against this number. **Better targeting is worth
more than more speed**, because an anti-ban budget limits the throughput.

---

## 7. The flat modules in the root directory

These files are before the layered package. They still do real work.

| File | Purpose |
|---|---|
| `app.py` | The entry point. 44 lines: page configuration, the login gate, the page list. |
| `worker.py` | The crawl worker. `fetch_history` still holds the main loop. |
| `db_pg.py` | The Postgres layer. The authority for everything not yet moved. |
| `config.py` | The credentials and the crawl tunable values. |
| `account_manager.py` | The roster of Telegram accounts, and the login inside the console. |
| `process_manager.py` | Start and stop the worker processes. |
| `rescore_channels.py` | A one-time pass over data that the system already holds. |
| `login.py` | An interactive Telethon login, for a new account. |

`export_graph.py` and `backfill_channel_full.py` moved to [`orphaned/`](orphaned/) on
2026-08-25 with `merge_runs.py` and `settle_known_resolves.py`. Nothing imports them and
nothing runs them; see that directory's README before running any of them.


`ui_common.py` moved into `crawler/presentation/streamlit/evidence.py`, `link_check.py` into
`crawler/adapters/link_check.py`, and `detect_backups.py` into `scripts/` — each is now
where its layer or its "run by hand" nature says it belongs, with no callers left pointing
at the old root-level path.

> **CAUTION: `config.py` writes to its own module variables at import.** It reads
> `runtime_overrides.json`. The values are therefore for the full process, not for one
> analyst. A change becomes effective for the workers that start after it. The permitted
> limits are in `crawler/domain/policy/crawl_limits.py`. A file that a person edits by hand
> cannot go past those limits.

---

## 8. Rules that experience made necessary

To change one of these, you need a better reason than "it looks wrong". `CLAUDE.md` (kept on the build machine, not in this repository) gives the
full list with the measurements. These are the most important.

**An `access_hash` belongs to one account.** The hash that account A holds for a channel has
no meaning for account B. It causes a `ChannelInvalidError`, which looks like a channel that
is gone. This is also why an account can only fetch the channels that it resolved itself.

**A Telegram file reference expires.** Download the media during the crawl. Do not keep a
reference and use it later.

**An album caption is on one message only.** The other messages in the album have no text.
Code that counts "messages with text" must use `grouped_id`. If it does not, it reports a
channel as image-only when the channel is not.

**A single `@mention` waits. It does not go into the queue.** One high-risk channel that
trades Telegram handles made 35 useless targets. A `t.me` link is a deliberate share, so a
link does go into the queue immediately.

**The origin is more important than everything else in the queue.**
`ANALYST_REQUEST` > `ADMIN_SEED` > `DISCOVERED`. Work that a person asked for wins against
any quantity of evidence that the crawl found.

**The text that you show and the text that you extract from are different.**
`RawMessage.text` is the evidence. `text_for_extraction` adds the URLs that are hidden in
buttons. If you keep the second form, you show an analyst a message that the channel never
published.

**A crawl is not a status check.** A restricted channel gives an empty history and no error.
`bans.status()` reports `unchecked`, not `live`, when no person has looked.

**Fold Unicode before you match a keyword.** The operators write their titles in mathematical
bold letters, such as `𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊`. `str.lower()` does not change these. Use
`extractors.fold_text`.

**Never invent a country code.** Ten digits that start with 6 to 9 can be an Indian mobile
number, a Telegram user ID, or the size of a trade. `phones.normalize` refuses to make an
assumption without independent evidence.

---

## 9. Known gaps

- **`DOWNLOAD_APK` is off.** The path is complete and tested against a synthetic package. No
  APK has been downloaded. To make it active is to collect live malware onto the crawler box.
  This is a deliberate decision, not a default.
- **The resolve budget limits the throughput.** The limits are for each account, by design.
  The three accounts give approximately 110 resolves each hour. More accounts is the correct
  answer, not higher limits.
- **Liveness coverage is thin, but the answer now travels.** Each document says whether a
  channel is still up: the channel report has a **Still up?** row, the search report and
  Reverse Lookup have a column, and the CSV has `status_state` and `status_checked_at`.
  **"Not checked" is never shown as "live".** What is thin is the coverage: only about 400 of
  5,800 channels carry a check, and each one is a by-product of a resolve. `RECHECK_STATUS`
  has never had a task created, so a sweep is a decision about the queue, not about the code.
- **The OCR system is built, but it gets little work.** The pull API, the queue and the
  desktop client exist. Only six channels have images and no text.
- **Streamlit is not a hardened web application.** Authentication and roles exist. They are
  not a security boundary against a hostile network. The console is on the LAN, behind nginx,
  which terminates TLS. Streamlit listens on `127.0.0.1:8501` only. The certificate is
  self-signed.
- **HTTP/2 must stay off in the nginx configuration.** WebSockets cannot use the HTTP
  `Upgrade` mechanism with h2, and Streamlit uses WebSockets after the first paint.

---

## 10. Other documents

| Document | Contents |
|---|---|
| `CLAUDE.md` | The full engineering guide: every measurement, every invariant, and why each is there. **Kept on the build machine and deliberately not in this repository.** Ask the crawler team for it before changing anything below the presentation layer. |
| [`docs/how-the-crawl-works.md`](docs/how-the-crawl-works.md) | The Telegram layer, and how a reference becomes a crawled channel. Measured. |
| [`docs/unified-index.md`](docs/unified-index.md) | The design note for the `intel` schema. |
| [`deploy/README.md`](deploy/README.md) | How to host the console. The certificate, nginx, systemd. |
| [`ocr_client/README.md`](ocr_client/README.md) | How to install an OCR desktop. |
