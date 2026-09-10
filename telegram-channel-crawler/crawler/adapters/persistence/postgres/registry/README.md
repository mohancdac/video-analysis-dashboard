# `registry/` — the analysts, the sessions, the audit log

The `registry` schema is global. An analyst does not belong to a run, and an audit trail that
a person can lose with a run is not an audit trail.

| Module | Contents |
|---|---|
| `schema.py` | The DDL for the schema. |
| `analyst_repository.py` | Storage for the logins. |
| `session_repository.py` | Storage for the sign-in sessions. |
| `audit_log.py` | The audit log. |

## The analysts

A row holds the username, the role, the password hash and the active state. The rules for the
hash and for a lockout are in `domain/policy/credentials.py`, not here.

To make the first admin, use the CLI:

```bash
.venv/bin/python -m crawler.presentation.cli.bootstrap_admin --username <name>
```

**This command refuses to run when `registry.analysts` is not empty.** After the first admin,
a person creates each account from the Analysts page. The action then has a name against it.

## The sessions

A refresh of the browser does not sign an analyst out. `domain/policy/sessions.py` and
the API's session cookie keep the session across requests.

The token in the cookie is a reference. It is not the identity. The server holds the session
row, so an admin who deactivates an account ends the session of that account.

## The audit log

Each guarded use case writes here. It writes the successes **and the refusals**. A refusal
that nobody records is a refusal that nobody can count.

For anything that replaces a value, the row holds the old value together with the new one.
"The score changed to 85" is much less useful than "the score changed from 12 to 85".

> **WARNING: Never put a credential into an audit record.** Login codes, 2FA passwords and
> `api_hash` all go through the use cases. They are absent from each `detail` field on
> purpose. Record *if* an account has its own API credentials. Do not record what they are.
>
> The same rule is true for a report. A row records that the system made a document. It does
> not hold a second copy of the evidence in that document.
