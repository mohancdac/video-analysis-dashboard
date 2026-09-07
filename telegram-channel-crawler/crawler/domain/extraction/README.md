# `crawler/domain/extraction/` — get structure out of text

These modules read text and give back structure: references to other channels, indicators,
and the meaning of a seed that a person typed.

| Module | Contents |
|---|---|
| `extractors.py` | The indicators, the references, and the classification of a channel. 1006 lines. |
| `phones.py` | Find a phone number, and say which rule found it. |
| `seeds.py` | Find out what a hand-typed seed refers to. |
| `website_query.py` | Turn a pasted website into a form that matches the stored domains. |

## `extractors.py`

This module finds the domains, the URLs, the crypto wallets, the UPI IDs and the e-mail
addresses. It also finds each reference to a different channel. Then it gives the channel a
risk score and a classification.

`analyze_channel` returns `(language, risk_score, classifier_result, reasons, india)`.

> **CAUTION: fold Unicode before you match a keyword.** The operators write their titles in
> mathematical bold letters, such as `𝐌𝐀𝐇𝐀𝐃𝐄𝐕 𝐁𝐎𝐎𝐊`. `str.lower()` does not change these
> characters. Use `extractors.fold_text`.

**The description comes only from `GetFullChannel`.** The Channel object that a resolve
returns has neither the bio nor the member count. Their absence made each risk score worse,
and no person saw this until the system added that call.

### Do not put word boundaries on `bet` and `stake`

This looks like an obvious correction. It is a regression, and a measurement on 2026-08-05
proved it.

Betting brands join their words together. A word boundary would stop the match on
`Rainbet.com` (risk 100), `1xbet`, `МелБет` and `Леонбетс` (risk 100 and 90),
`Bitcoinslots chat` (80), `Linebet`, `BETWINNER`, `BetHustlers` and `DegenerateBets`. Of the
25 crawled channels that matched only on a substring inside a word, **9 are High Risk
(Gambling)**.

The true false positives are a few container words: `beta`, `better`, `between`, `promotion`
and `tonstakers`. If a person corrects this, the correct shape is a short negative list. It
is not a boundary rule.

## `phones.py`

> **WARNING: Never invent a country code.** Ten digits that start with 6 to 9 can be an
> Indian mobile number, a Telegram user ID, or the size of a trade.

`phones.normalize` refuses to make an assumption. It needs independent evidence, such as a
contact word near the number, or an explicit prefix. An earlier version put `+91` on numbers
from Russian channels and from a USDT trade bot.

Each row records the rule that found it, in the `source` column. Rows from before that column
existed keep `NULL`. This reads correctly: the old rule recorded no provenance, and no person
can give it one after the event.

## `website_query.py`

A stored domain is not a clean hostname. The column `message_domains` holds what
`urlparse().netloc` gave. Real examples from the live data:

- `local.adspower.com:50325` — the port is still there
- `docs.chartfidocs.xyz⁠` — a word joiner character is at the end
- `viviearn.com🌪` — an emoji
- `https:` — a URL that is not correct
- `xn--mdium-bsa.com` and `дом.рф` — both forms of an international name

> **WARNING: Never compare a domain with `=`, `LIKE` or `in` against text that a person
> supplied.** Normalise both sides with `website_query.normalize_host`.

**A comparison against a public suffix is not a substring match.** `notsharkroll.io` ends
with the same letters as `sharkroll.io`. `sharkroll.io.evil.com` starts with them. The
correct test for a subdomain is `host == q or host.endswith("." + q)`. It is never
`q in host`. For an IP address, the system does not expand subdomains at all.

## `seeds.py`

`parse_seed` accepts a bare handle, `@handle`, a `t.me` link, an invite link, or a numeric
ID. A differential check against the first implementation covers 29 inputs. See
`tests/test_seed_parsing.py`.
