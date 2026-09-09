"""The logs this box already keeps, read for the console.

**Nothing here is new output.** Every stream below is written by something that was already
running -- nginx, systemd, the worker processes -- and this module only reads them. That is
the whole design: a log the console invents is a second copy of what journald already holds,
with its own rotation to get wrong.

**The stream name is matched against `STREAMS` and never turned into a path.** The same rule
`operations.worker_log` follows, and the reason it is safe: nothing a caller sends reaches the
filesystem or a command line.

Two kinds of source, because the two logs are kept differently:

- a **file**, tailed by byte offset through `process_manager.tail_file`, the reader the worker
  panels already use;
- a **journal unit**, which has no byte offset. `journalctl` gives an opaque cursor instead,
  and `--after-cursor` reads what arrived since -- the same contract with a string where the
  file has an integer, which is why the offset crosses the API as either.
"""

import subprocess

import process_manager

#: How many lines a cold read of a journal unit returns. Roughly a screen and a half: enough
#: to see the shape of what just happened without waiting for a page of history.
JOURNAL_LINES = 300

#: How long to wait on `journalctl`. It reads a local file; if it has not answered in this
#: long, something is wrong with the box and a hung panel would hide that.
JOURNAL_TIMEOUT = 10

#: What may be read, in the order a person diagnosing a failure asks for it. Each entry says
#: which question it answers, because four panes of scrolling text with no captions is not
#: diagnosis -- it is decoration.
STREAMS = {
    "api": {
        "label": "API traffic",
        "asks": "who called what, and what came back",
        "kind": "file",
        "path": "/var/log/nginx/access.log",
        # Readable because the service account is in `adm`, the group nginx's logs belong to.
        # If that ever stops being true the answer is a group, never a sudo rule.
        "note": "Every request through nginx: address, method, path, status, bytes. "
                "No request or response bodies -- they carry bearer tokens, login codes and "
                "the evidence itself.",
    },
    "faults": {
        "label": "API faults",
        "asks": "what broke, with the traceback",
        "kind": "journal",
        "unit": "telegram-crawler-api",
        "note": "Warnings and tracebacks from the API process. Quiet is the normal state.",
    },
    "delivery": {
        "label": "Result delivery",
        "asks": "did a finished channel reach the complaint-tracking tool",
        "kind": "journal",
        "unit": "complaint-dispatch",
        "note": "One line per pass of the dispatch timer, every minute.",
    },
    "console": {
        "label": "Console (Streamlit)",
        "asks": "what the old console is doing, and what it raised",
        "kind": "journal",
        "unit": "telegram-crawler-ui",
        "note": "Where a Streamlit traceback lands. The browser shows none of them.",
    },
}


def streams():
    """The table, as a client needs it. The names are the API's vocabulary, not paths."""
    return [{"stream": key, "label": s["label"], "asks": s["asks"], "note": s["note"],
             "source": s.get("path") or f"journalctl -u {s.get('unit')}"}
            for key, s in STREAMS.items()]


def tail(stream, offset=None):
    """New output for one stream since `offset`. Same four flags the worker log returns.

    `offset` is a byte position for a file and an opaque cursor for a journal unit. A caller
    sends back whatever it was given and never reads it, so the two stay one contract.
    """
    spec = STREAMS[stream]
    if spec["kind"] == "file":
        return process_manager.tail_file(spec["path"], _int_or_none(offset))
    return _journal(spec["unit"], offset)


def _int_or_none(offset):
    try:
        return None if offset in (None, "") else int(offset)
    except (TypeError, ValueError):
        # A cursor sent to a file stream, most likely a client that switched panes. Read the
        # tail rather than failing: the panel recovers itself on the next poll.
        return None


def _journal(unit, cursor=None):
    """`journalctl` for one unit, continuing from `cursor` when there is one.

    Failure is returned rather than raised, in the same shape as success. A missing unit, no
    permission to read the journal, or journalctl not being installed are all things the panel
    has to be able to say -- and none of them is a reason to fail the whole page.
    """
    argv = ["journalctl", "-u", unit, "--no-pager", "--output", "short-iso", "--show-cursor"]
    argv += (["--after-cursor", cursor] if cursor else ["-n", str(JOURNAL_LINES)])
    try:
        done = subprocess.run(argv, capture_output=True, text=True, timeout=JOURNAL_TIMEOUT)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"lines": [f"Could not read the journal: {exc}"], "offset": cursor,
                "rotated": False, "skipped": False, "missing": True}

    if done.returncode != 0:
        return {"lines": [(done.stderr or "journalctl failed").strip()], "offset": cursor,
                "rotated": False, "skipped": False, "missing": True}

    lines, next_cursor = [], cursor
    for line in done.stdout.splitlines():
        # journalctl prints the cursor as its last line, prefixed. It is not output.
        if line.startswith("-- cursor:"):
            next_cursor = line.split(":", 1)[1].strip()
            continue
        if line.startswith("-- ") and line.endswith(" --"):
            continue           # "-- No entries --", "-- Boot ... --"
        lines.append(line)
    return {"lines": lines, "offset": next_cursor,
            "rotated": False, "skipped": False, "missing": False}
