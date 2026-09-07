# `crawler/` — the layered package

This package holds the parts of the system that have a clean structure. The flat modules in
the root directory (`db_pg.py`, `worker.py`, `config.py`) are older. They still do real work.
See section 4 of the [root README](../README.md).

## The four layers

Read the arrow as "can import".

```
presentation  ──►  application  ──►  domain
     │                  ▲              ▲
     └──►  adapters ────┘──────────────┘
```

**An inner layer knows nothing about an outer layer.** This is the one rule that controls the
shape of the package.

| Layer | Directory | What it holds | What it must not do |
|---|---|---|---|
| domain | [`domain/`](domain/) | The rules, the values, the extraction | Import anything but the standard library |
| application | [`application/`](application/) | One module for each use case | Open a connection. Do input or output. |
| adapters | [`adapters/`](adapters/) | Postgres, Telethon, the disk, the renderers | Hold a business rule |
| presentation | [`presentation/`](presentation/) | The Streamlit pages, the OCR API, the CLI | Do an authorization check |

## Why the rule has a tool

Python cannot make this rule true. Nothing stops a domain module from an import of
`psycopg2`. The file `.importlinter` in the root directory does the check instead.

```bash
.venv/bin/lint-imports
```

This command must stay green. If a contract fails, the layers are wrong. The contract is not
wrong.

## What each layer gives you

**The domain layer is the reason the tests are fast.** A rule that takes its data as
arguments needs no database. 1351 tests run in about 10 seconds because most of the rules are
plain functions.

**The application layer is where authorization lives.** `require(actor, Action.X)` is the
first line of each guarded use case. It is not in the view. To hide a page is navigation. The
function is still possible to import, and the next view that a person writes will not know
that it must ask.

**The adapters layer holds the boundary.** `adapters/telegram/telethon_source.py` is the only
module that knows what MTProto is. Each other module receives domain values.

**The presentation layer catches `NotAuthorized`** and shows a message. It does not show a
traceback.

## How to add a guarded operation

Do these steps in this order. Anything destructive, or anything that spends the shared API
budget, is a guarded operation.

1. Add an `Action` to `domain/policy/permissions.py`. **A new `Action` is for the admin only
   until you put it in `_ANALYST_ACTIONS`.** To forget to give a capability is a support
   request. To forget to hold one back is an incident.
2. Write the use case in `application/`. Make `require(actor, Action.X)` the first line,
   before any check of the input. A caller without permission must get "not permitted". The
   caller must not get a parse error, because that suggests the operation was otherwise
   possible.
3. Take the dependencies as keyword arguments, such as `*, tasks, audit=None`. Never open a
   connection.
4. Write the result to the audit log. Write the refusals also. For anything that replaces a
   value, record the old value together with the new one.
5. Connect the use case to a view through `presentation/streamlit/deps.py`. Catch
   `NotAuthorized` and show it as a message.
6. Test that the refusal **does not reach the repository**. A check that happens after the
   delete is decoration. Each guard test asserts `calls == []`.

> **WARNING: Never put a credential into an audit record.** Login codes, 2FA passwords and
> `api_hash` all go through the use cases. They are absent from each `detail` field on
> purpose. Record *if* an account has its own API credentials. Do not record what they are.
