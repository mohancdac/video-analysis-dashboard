# `crawler/presentation/cli/` — the command-line entry points

These are thin. Each one reads the arguments, builds the dependencies, and calls a use case.
No logic is here.

| Module | Purpose |
|---|---|
| `bootstrap_admin.py` | Create the very first admin account. |

## `bootstrap_admin`

```bash
.venv/bin/python -m crawler.presentation.cli.bootstrap_admin --username <name>
```

The command asks for a password, and it prints nothing secret.

> **CAUTION: This command refuses to run when `registry.analysts` is not empty.**

The reason is attribution. This is the one action that no signed-in person can perform,
because at that moment no person can sign in. After the first admin exists, each account
comes from the Analysts page. The audit log then holds the name of the admin who made it.

A bootstrap command that a person can run at any time is a permanent way to make an
unattributed admin.
