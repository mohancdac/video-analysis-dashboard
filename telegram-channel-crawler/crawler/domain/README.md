# `crawler/domain/` — the rules and the values

This layer is what the system is about. It does not know how the data is stored, and it does
not know how the data is shown.

**This layer imports the standard library and nothing else.** No `psycopg2`. No `telethon`.
No `streamlit`. No `config`. Contract 2 in `.importlinter` makes this check.

## Why this rule earns its cost

**The tests are plain function calls.** Most of the 1351 tests need no database and no
network. They run in about 10 seconds. A rule that you can only reach through Postgres is a
rule that nobody tests thoroughly, and these rules control how the crawl spends a limited API
budget.

**A rule has one home.** `frontier.py` decides which references are worth an API call. The
adapter does the query and gives the facts to the policy. The policy decides. When the gate
was in the SQL, the same rule was in two places, and the two became different.

## The sub-packages

| Directory | Contents |
|---|---|
| [`policy/`](policy/) | The rules that decide things. 12 modules. This is the part worth an argument. |
| [`extraction/`](extraction/) | Get structure out of text: references, indicators, seeds, normalisation. |
| [`entities/`](entities/) | The nouns, as immutable values. Not database rows. |
| [`ports/`](ports/) | What the domain needs from the outside, written as Protocols. |

`errors.py` is at the top level. It says how a crawl attempt can fail, in words that the
scheduler understands: `PermanentCrawlError`, `RetryableCrawlError`, `FloodWait`,
`ChannelPrivate`.

> **CAUTION: An unknown crawl error is retryable, not permanent.** Fail closed in the safe
> direction. If you make the other choice, the system abandons channels quietly.

## How to add a rule

1. Put the module in `policy/`.
2. Make the function take everything that it needs as an argument. This includes `now`. A
   rule that reads the clock is a rule that you cannot test at a chosen time.
3. If the rule needs data, the caller collects the data. The policy does not go and get it.
4. Test the rule completely, with plain function calls.

`frontier.py` is the model to copy. The adapter runs the query. The policy decides.
