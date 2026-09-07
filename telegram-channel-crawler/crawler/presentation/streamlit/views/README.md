# `views/` — one module for each screen

Each module has a `main()`. `nav._PAGES` connects the module to the `Action` that gates it.

The `Action` in `_PAGES` decides who can open the page. Checked against `permissions.can`:

| Module | Page | Lines | Gate | Who can open it |
|---|---|---|---|---|
| `dashboard.py` | Dashboard | 1712 | `VIEW_DASHBOARD` | Analyst and admin |
| `investigation.py` | Investigation | 2581 | `VIEW_INVESTIGATION` | Analyst and admin |
| `reverse_lookup.py` | Reverse Lookup | 912 | `WEBSITE_REVERSE_LOOKUP` | Analyst and admin |
| `seeds.py` | Seeds | 174 | `SEED_ADD` | Admin |
| `control_center.py` | Control Center | 1593 | `VIEW_CONTROL_CENTER` | Admin |
| `analysts.py` | Analysts | 215 | `ANALYST_MANAGE` | Admin |

## Dashboard

Each channel, in risk bands: High (60 or more), Medium (30 to 59), Low (less than 30), and
Unassessed. Also a tab for **Already banned**, and the network graph.

**Unassessed is separate from Low, on purpose.** A channel that the system could not read —
image only, or restricted so that it gave an empty history — scores 0 because there was no
evidence. That is not the same as clean. To leave those in Low reads as a clean report for
exactly the channels that still need a person to look.

**Below 30, a ban takes the row out of both bands.** "Low Risk" would read as a clean report
for a channel that Telegram removed. "Unassessed" would read as a channel that nobody
examined. Those are the two errors that the split exists to keep apart. At 30 or more, the
channel stays in its risk tab as well.

## Investigation

The full case file for one channel, on one page: the identity, the verdict, the indicators,
the websites, the media, the messages, the network and the images.

The reports come from here. Four buttons at the end: open the PDF, download the PDF, open the
Word file, download the Word file.

An analyst can also do these actions:

- Re-fetch the channel, with a chosen message count.
- Score the channel again from the stored evidence.
- **Set the risk by hand**, with a reason of at least 10 characters.
- Ask for a status check: is this channel still up?

## Reverse Lookup

Paste anything. The page sweeps each selector kind at one time and gives an answer for each
kind.

The page answers **for each kind, not as one merged list**. Six kinds (domain, url, wallet,
phone, email, upi) share one path. **Three cannot**, and this is why one shape for all nine
would make the page worse:

- A channel **title** is not in `intel` at all.
- A **message** is not an identifier.
- An **image** has no text value to list.

**Each value carries its own channels.** A merged list of channels cannot say which channel
goes with which website, and that is the true question.

**An empty section says which kind of empty it is.** No wallet match against the 16,555
wallets that the crawl collected is a statement about the query. No APK match against 0
collected is a statement about the crawl. `search.empty_note` carries that denominator.

Two checkboxes are off by default: message text, and the text that OCR read from images. They
cost about 0.9 seconds together, and six or seven analysts must not each pay for a full scan
on every search.

## Seeds

What a person told the crawler to look at, and the result. The column **Why** gives the
reason. Most of those reasons are not errors: a bot handle, or a channel that the system
already holds, is an ordinary result.

The gate is `SEED_ADD`, which is admin only. A seed is a permanent root of the crawl, so it
changes what each analyst sees. The page shows the list and adds to it, and those are the
same capability.

## Control Center

The operational cockpit: the workers, the queue, the Telegram accounts, the OCR desktops, the
tunable values and the runs.

The panel **Why tasks are not finishing** lists the failed tasks and the tasks that keep
returning to the queue, with the reason for each one. A task that fails and returns to PENDING
never reaches the FAILED count, so a page that lists only FAILED reports a queue that looks
healthy while the same work fails again and again.

## Analysts

Create a login, deactivate one, change a role, reset a password. Admin only.

---

## The rules for a module in this directory

> **WARNING: Make no `st.*` call at module level.** Streamlit imports a view one time and
> runs `main()` on each rerun. A stylesheet at module level appears on the first load and then
> disappears. Keep the CSS in a `_CSS` constant and inject it inside `main()`.

> **WARNING: Never write a function directly above a decorated one.** Python attaches the
> decorator to the `def` that comes after it. A function that you put between
> `@st.cache_data` and its target becomes the cached one, and the target loses its cache.
> `tests/test_no_cached_widgets.py` finds this.

**Restart Streamlit after you add a page.** A rerun does not find it.
