# `crawler/adapters/` — everything that speaks to something outside this process

An adapter connects the inner layers to a real technology: Postgres, Telegram, the disk, a
browser that makes a PDF.

**An adapter holds no business rule.** It runs a query and gives the rows to a policy. If you
find a decision in an adapter, that decision belongs in `domain/policy/`.

## The sub-packages

| Directory | Contents |
|---|---|
| [`persistence/`](persistence/) | Postgres. One repository for each aggregate, plus the four global schemas. |
| [`telegram/`](telegram/) | Telethon. **The only place that knows what MTProto is.** |
| [`storage/`](storage/) | The media store on the local disk, addressed by content. |

## The modules at the top level

| Module | Contents |
|---|---|
| `reporting.py` | HTML to PDF, with headless Chrome. |
| `docx_report.py` | The same HTML to a Word document, with `python-docx`. |
| `runs.py` | Reset and inspect the dataset, across the stores it spans. Create, clone and delete went on 2026-08-25 — one dataset exists and no page offered them. |
| `settings.py` | The file of crawl overrides, `runtime_overrides.json`. |
| `llm/lmstudio.py` | The name gate: a local model, asked whether a channel name is in scope. Fails to "no opinion", never to an exception. |

## The renderers

`reporting.py` uses headless Chrome and not a Python PDF library. The reason is the fonts.
The channel titles use Devanagari, Cyrillic and mathematical bold letters. Chrome uses the
font fallback of the operating system. A Python library needs you to name each font.

`docx_report.py` reads the same HTML string that the PDF renderer receives. It does not walk
the case file by itself.

> **CAUTION: A renderer declares `FORMAT`, `EXTENSION` and `MIME` on the class.** These must
> not be at module level only. The audit log reads them from the instance. A constant that
> was at module level only recorded each Word report as a PDF, until a test found it.

## `settings.py` and the tunable values

`config.py` in the root directory writes to its own module variables at import. It reads
`runtime_overrides.json`. The values are therefore for the full process, not for one analyst.
A change becomes effective for the workers that start after it.

The permitted limits are in `domain/policy/crawl_limits.py`. A file that a person edits by
hand cannot go past those limits.

`RuntimeOverrides.read()` never raises an exception. A file that is damaged must not stop the
Control Center from opening. The Control Center is the page where a person would correct the
file.
