# `crawler/presentation/client/` — one interface, two transports

A view asks `client.for_run(run)` for what it needs. In this process that reaches the
database directly; with `CRAWLER_API_URL` and `CRAWLER_API_TOKEN` set it reaches the API
instead. The view cannot tell which, and does not need to.

| | |
|---|---|
| `base.py` | The operations a view may ask for. |
| `local.py` | In process: opens a connection, calls the use case. |
| `http.py` | Over HTTP: calls the API. |
| `wire.py` | The JSON form of a result, **defined once** for both sides. |

## Why this exists

Streamlit is meant to be replaced later. Without this, "later" means rewriting every call
site in ~8,000 lines of view code, and the API's gaps only surface on the day of the
rewrite — when there is no working page left to compare against.

With it, replacing the UI is a transport change: the operations already exist and are
already exercised over the wire. It found its first gap immediately — `/api/search` returned
a flattened body that could not rebuild what the Reverse Lookup page renders, so the endpoint
gained `full=true`.

## Verified

62 operations, `LocalClient` against a running `HttpClient`, over the live dataset:
**identical**. `tests/test_client_parity.py` holds the interface and the wire format in place
afterwards.

HTTP costs a flat **~10 ms** per call, not a multiplier:

| operation | local | http |
|---|---|---|
| `channel_messages` | 8 ms | 18 ms |
| `channel` | 12 ms | 21 ms |
| `iocs` | 34 ms | 43 ms |
| `channel_network` | 37 ms | 47 ms |
| `channel_evidence` | 217 ms | 230 ms |
| `search` | 357 ms | 363 ms |

So the overhead matters on cheap calls and disappears on the ones that do real work.

## Flipping a page

`views/reverse_lookup.py` goes through `client.for_run`. Set the two variables and it runs
over the API with the same evidence on the page — measured at 342 ms local, 352 ms HTTP.

```bash
export CRAWLER_API_URL=https://cdac-Latitude-5430/api
export CRAWLER_API_TOKEN=tgc_...      # from application/service_admin.issue_credential
```

Both must be set; a URL without a token would 401 every request, so the selector falls back
to local rather than breaking the page.

## The one asymmetry, stated rather than hidden

`search(actor, ...)` takes an actor because the local path authorises with it. The HTTP path
authorises with the credential instead and ignores the argument. The permission outcome can
therefore differ between backends — the service role holds seven of thirty-eight actions,
an analyst holds more.
