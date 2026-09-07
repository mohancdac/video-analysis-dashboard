# `web/` — the React console

Replacing the Streamlit console one screen at a time. **Streamlit stays running and
authoritative** until every screen here has been checked against it; nothing has been deleted.

| | |
|---|---|
| Ported | **All of them** — Login, Dashboard, Investigation, Reverse Lookup, Fetch, Seeds, Analysts, Control Center |
| Still Streamlit | Nothing. It stays running and authoritative until every screen is verified. |

Reverse Lookup was taken out of size order deliberately: Seeds and Analysts are both
admin-only, so until it landed an ordinary analyst gained nothing from the new console and was
shown a screen saying where their work still lived. That screen is still there for a role with
nothing ported, which is no longer anybody.

### What Reverse Lookup must not lose

- **Answered per kind, never merged.** Nine sections in a fixed order, every one rendered
  including the empty ones.
- **Three kinds of empty**, and the screen states which. `corpus > 0` is about the *query*
  ("no match, out of 33,859 collected"); `corpus == 0` is about the *crawl*; a section that was
  not searched is weaker than both and says so.
- **The tier is part of the finding.** `exact` > `subdomain` > `contains` > `message_text`,
  shown on every row and styled so a glance ranks them. An earlier version of the old page
  conflated these and returned 319 substring URLs for `dedust.io` as though they were the thing
  asked for.
- **Every value carries its own channels, with the true count.** Verified live: 12 shown of
  676, and it says so — showing twelve and calling it twelve is the silent truncation
  everything else here avoids.
- **Co-occurrence is ranked by exclusivity**, not raw count.

### What Fetch must not lose

- **The queue is shown before the form.** A pin is exclusive, so a task named for a busy
  account waits behind that account however idle the rest are. Reading the queue first is what
  makes choosing a crawler a decision rather than a guess.
- **An account that cannot take the work is offered and labelled**, never hidden. Hiding it
  turns "why is this greyed out" into "why is this one missing", which has no answer.
- **A queued job is not a running job**, and a claim with no process behind it is neither. The
  card says "Stalled" and offers to return it to the queue, because an orphaned claim blocks
  its channel for the whole six-hour lease.
- **The plan is stated in words before anything is spent** — including that a narrowed read
  will not re-score the channel, and that skipping attachments costs image search, OCR and any
  .apk, permanently, because Telegram file references expire.
- **The launch id lives in the URL**, so a reload keeps watching the job instead of losing it
  while it runs on unwatched.
- **The vocabularies are served, not copied.** `/api/fetch-options` carries the media kinds,
  the content split, the presets and the stages; a second list in TypeScript would keep
  offering a filter the worker stopped honouring.

### What the Dashboard must not lose

- **The bands are named, never derived.** `/api/overview/channels?band=` buckets with
  `risk.bucket`, the same call that produced the counts on the tabs, so a row cannot land
  under a label it contradicts. Verified live: all five listing totals equal their tab counts.
- **Unassessed is not Low, and a ban is neither.** A channel that could not be read scores 0
  for lack of evidence; a restricted one below the cutoff appears only under Already banned.
- **The bands do not sum to the total, and the page says so.** Above the cutoff a restricted
  channel is genuinely high risk *and* banned.
- **A capped canvas says it is capped.** `shown` against `total_matching` on every draw.
- **Fill and border answer different questions** on a graph node: fill is whether we have read
  it, border is what we found. A dashed border is a Telegram restriction.
- **The graph is drawn on demand.** It is the one panel that costs a round trip and a layout
  pass, and its engine is a separate chunk so no other screen carries it.

### What Investigation must not lose

- **The effective verdict, with both numbers when they disagree.** "The model said 12, we say
  85" is the finding; one number alone makes an override unreviewable.
- **An override does not overwrite the classifier.** It is stored beside it and resolved on
  read, because a re-scan rewrites the classifier's columns wholesale.
- **Why it scored what it did.** Every signal, its tier and the exact words matched — a score
  with no reasoning asks the reader to take the machine's word for it.
- **`blocked` is not `dead`, and unchecked is neither.** A site refusing our request is up.
- **Hidden websites are not deleted.** They still score; the row says why it is off the list.
- **A cluster without shared infrastructure says so.** References alone are a weaker claim
  than a cluster looks, and the shared domain, wallet or UPI ID is the hard evidence.
- **The neighbourhood is drawn as the induced subgraph, not a star.** A star of "what this
  channel points at" cannot show that two of its neighbours cite each other, which is the
  whole reason a cluster is a cluster rather than a list with lines on it.
- **The graph has its own, louder palette.** The rest of the console is read as text for
  hours, so its risk colours are hints; a 3px border on a 14px dot against a dark field is
  the opposite problem. Its own token group, so brightening the canvas never brightens a
  badge in a table.
- **Unresolved references render as text, not as a dead link.** "We saw this handle and never
  resolved it" is an answer.
- **OCR text is machine-read, not evidence**, and the content hash is shown beside it.
- **The channel is in the URL**, so a case file can be bookmarked and pasted to a colleague.

### What the Control Center must not lose

- **A running worker PROCESS decides "crawling", never the CLAIMED count.** Combined with
  `or`, a claim left by a dead worker reported an active crawl for eight days with nothing
  running. Stale claims are still shown — as claims, with the lease that will release them.
- **Two budgets per account, and the drift between them.** The cap is read once at worker
  startup, so an edit applies to the *next* start. One number cannot tell a stale worker from
  a correct one.
- **The account roster is the union of both places that know one.** The database and
  `process_manager` disagree — five against four here, with different names for the same
  account. Built from either alone, a real account disappears, and the one that disappeared
  held the only read access to a live target.
- **Most queue failures are not incidents**, and the reason says which are.
- **Clearing the pending queue is not undoable** and deletes work the crawl found, not only
  work somebody asked for.
- **The OCR queue is global**, unlike every other tab on the page.
- **A tunable's bounds come from the server**, so a form cannot offer a value the policy then
  clamps.

## Running it

**The API must be running for anything to work** — with it down, the console loads and every
call fails. Two ways round, and both serve the console and the API from ONE origin, which is
not optional: the session cookie is `SameSite=Strict`, so a second origin would have the
browser drop it on every request and look like a login that silently never works.

```bash
# One process. Build once, then open http://localhost:8601
npm --prefix web install && npm --prefix web run build
PYTHONPATH=. .venv/bin/uvicorn crawler.presentation.api.app:app --port 8601
```

```bash
# Two processes, with hot reload. Open http://localhost:5173
PYTHONPATH=. .venv/bin/uvicorn crawler.presentation.api.app:app --port 8601   # terminal 1
npm --prefix web run dev                                                       # terminal 2
```

`http://localhost:8601/` serves the console when `dist/` exists, and a 503 saying how to build
it when it does not. It is never a bare 404 — `{"detail":"Not Found"}` is the correct HTTP
answer to a question nobody meant to ask, and a confusing thing to hit while looking for the
console. `/api/...` that matches no endpoint still answers a JSON 404, because a caller who
asked for a missing endpoint and got HTML back cannot tell what went wrong.

Other scripts: `npm --prefix web run typecheck`.

## Layout

| | |
|---|---|
| `src/components/` | the shared set — every screen draws from here |
| `src/lib/api.ts` | the one way this app talks to the API |
| `src/lib/auth.tsx` | who is signed in, for the whole app |
| `src/pages/` | one file per screen |
| `tailwind.config.js` | **the design tokens, in one place** |

A screen that needs a component not in `src/components/` adds it *there* first, rather than
styling one off in place. One design followed everywhere is a property of where the components
live, not of anyone remembering — so `tests/test_web_components.py` enforces it rather than
trusting it:

- **No colour outside `tailwind.config.js`.** No hex literal, no `bg-[#abc123]`. The default
  palette is replaced rather than extended, so `bg-red-500` does not exist either.
- **No screen hand-rolls a control.** `<button>`, `<input>`, `<select>`, `<table>`, `<td>` are
  refused in `src/pages/` — each already exists as a component, and each carries something the
  raw element does not: a focus ring, a disabled treatment that stays readable, a label bound
  to its input, a table that does not stripe.
- **Every screen imports from `@/components`**, the barrel — not from a component's own path,
  which would sidestep the one place that says what the shared set contains.
- **Three rules that are not styling** are pinned directly: the risk badge renders the
  classifier's own numbers beside an override, `unchecked` liveness is never styled as healthy,
  and `EmptyState` has no default `kind` — a component with one would let a screen render all
  three kinds of empty as "No results".

All four checks were verified by breaking them.

**No hex codes outside `tailwind.config.js`.** Tailwind's default palette is replaced rather
than extended, so `bg-red-500` does not exist — the only colours available are the named ones,
and reaching for a shade that is not in the design is a build error rather than a drift.

## The session is an HttpOnly cookie

`/api/auth/login` sets `crawler_api_session`: `HttpOnly`, `SameSite=Strict`, `Secure` whenever
`X-Forwarded-Proto` says the browser is on TLS. **This app never sees the token** — there is no
`localStorage`, no `Authorization` header, and nothing to steal from a script on the page. It is
strictly better than the console's own cookie, which Streamlit has to write from JavaScript
because it has no server-side cookie API; that is also why the two carry different names.

`SameSite=Strict` removes CSRF from the whole write surface rather than defending 39 endpoints
one at a time. It costs nothing because the front end is served from the same origin as the
API — which is also why `vite.config.ts` proxies `/api` rather than pointing at a second port:
a cross-origin dev setup would drop the cookie on every request and look like a broken login.

Signed-in state comes from `GET /api/auth/me`, never from anything cached here. The server
re-reads the analyst on every request, so a deactivation lands **mid-session** — verified: the
very next request after `is_active = false` is a 401.

## Two rules that are not styling

**`allowed_actions` is a courtesy, not a boundary.** It decides what to draw, exactly as
`nav.specs_for` does in the console. Every screen must still handle a 403 it did not expect,
because `require()` inside each use case is the enforcement point and the answer can change
under a live session.

**A failed sign-in marks both fields.** Marking only the password would say which half was
right — which is the whole reason an unknown username and a wrong password return identical
wording. The screen must not undo at the edge what the API is careful about.

## Serving it

nginx serves `dist/` and proxies `/api` to the API on the same host, so the browser sees one
origin. Once Streamlit is gone, **HTTP/2 can be turned back on**: it is disabled today only
because Streamlit is WebSocket-driven and needs the HTTP `Upgrade` mechanism, which h2 has no
equivalent for. This app polls; it needs no WebSocket.
