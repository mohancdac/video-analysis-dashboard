"""What the crawl knobs are allowed to be.

These values pace a crawler against a rate-limited API that bans accounts, so the bounds
are not cosmetic. Until now they existed only as `min_value`/`max_value` on the Streamlit
widgets, which means they were enforced for someone using the form and not at all for a
hand-edited `runtime_overrides.json` — and that file is read at worker startup with
`globals()[key] = value`, no questions asked. An 80000-message pull typed into the file
would simply happen.

Pure and stdlib-only, so the bounds can be asserted directly rather than by driving a form.

Not the same thing as `config.py`'s defaults: those say what the crawler does normally,
these say what an operator is permitted to change it to.
"""

from dataclasses import dataclass

INT = "int"
FLOAT = "float"
BOOL = "bool"


@dataclass(frozen=True)
class Tunable:
    """One adjustable knob and the range it may take."""

    key: str
    kind: str
    minimum: float = None
    maximum: float = None
    note: str = ""


# Mirrors config._TUNABLE_KEYS. A key absent here cannot be written by the UI at all — the
# overlay in config.py applies whatever it finds, so an unrecognised key is either a typo
# that will silently do nothing or a setting nobody meant to expose.
TUNABLES = {
    t.key: t for t in (
        Tunable("MESSAGES_PER_CHANNEL", INT, 1, 10000,
                "messages pulled per channel per pass"),
        Tunable("MAX_CHANNELS_PER_RUN", INT, 1, 10000,
                "safety cap: a worker stops after this many channels"),
        Tunable("REQUEST_DELAY_MIN", FLOAT, 0.0, 60.0,
                "lower bound of the randomised per-call wait"),
        Tunable("REQUEST_DELAY_MAX", FLOAT, 0.0, 60.0,
                "upper bound of the randomised per-call wait"),
        Tunable("REQUEST_DELAY_SECONDS", FLOAT, 0.0, 60.0,
                "legacy base delay, superseded by MIN/MAX"),
        Tunable("RESOLVES_PER_HOUR", INT, 1, 500,
                "per-account cap on username resolutions — the flood-prone op"),
        Tunable("INVITE_CHECKS_PER_HOUR", INT, 0, 500,
                "stricter sub-cap on CheckChatInvite, the most ban-prone call"),
        Tunable("ENFORCE_NICHE_FILTER", BOOL),
        Tunable("FETCH_ADMINS", BOOL),
        Tunable("FETCH_FULL_CHANNEL", BOOL),
        Tunable("EXPAND_MIN_RISK", INT, 0, 100,
                "minimum risk of a referring channel before the frontier expands from it"),
    )
}


# Ceiling for an analyst-requested deeper re-fetch. Must match
# config.MAX_MESSAGES_PER_REQUEST — tests/test_crawl_limits.py asserts they agree, because a
# mismatch would let the UI queue a depth the worker then silently clamps, so the analyst
# would be told 8000 messages were coming and get 3000.
MAX_REFETCH_MESSAGES = 3000
MIN_REFETCH_MESSAGES = 1


def clamp_refetch_depth(value):
    """A requested re-fetch depth, coerced and clamped. Raises ValueError if unusable.

    Each message is a row plus its extraction work, and a long pull holds one account on one
    channel for the whole time — so a hand-typed depth is bounded rather than trusted.
    """
    try:
        depth = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Message depth must be a whole number, got {value!r}.") from None
    return max(MIN_REFETCH_MESSAGES, min(depth, MAX_REFETCH_MESSAGES))


def _coerce(tunable, value):
    """Value as the tunable's type, clamped to its bounds. Raises ValueError if unusable."""
    if tunable.kind == BOOL:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("true", "1", "yes", "on")
        return bool(value)

    number = float(value) if tunable.kind == FLOAT else int(value)
    if tunable.minimum is not None:
        number = max(tunable.minimum, number)
    if tunable.maximum is not None:
        number = min(tunable.maximum, number)
    return number


def effective_values(*, defaults, overrides):
    """What a newly started worker would use for each tunable.

    **The override file wins, and reading it is the whole point.** `config.py` applies the
    file with `globals()[key] = value` at import, so a long-running process holds whatever the
    file said when *it* started. Asking that process for a value therefore answers "what was
    saved before this server booted", not "what is saved" — and the Control Center did exactly
    that: it wrote the file on save, then re-read the values from the API's stale module
    globals and redrew the form with the old numbers. Saving looked like it did nothing.

    `defaults` is what the process believes; it is used only for keys the file does not carry,
    which is correct because for those the process's value IS the built-in default.

    A key in the file that is not a known tunable is ignored: `_TUNABLE_KEYS` in config.py
    decides what a worker will apply, and reporting a value no worker would use would be the
    same lie in the other direction.
    """
    values = dict(defaults or {})
    for key, value in (overrides or {}).items():
        if key in TUNABLES and value is not None:
            values[key] = value
    return values


def validate_overrides(values):
    """Return (cleaned, problems) for a proposed set of overrides.

    Out-of-range numbers are **clamped rather than rejected**, with a note, because the
    operator's intent is clear and a saved-but-corrected value is more useful than a form
    that refuses. Unknown keys and unusable types are dropped and reported — those are
    mistakes, not preferences.
    """
    cleaned, problems = {}, []

    for key, value in (values or {}).items():
        tunable = TUNABLES.get(key)
        if tunable is None:
            problems.append(f"{key}: not an adjustable setting — ignored.")
            continue
        if value is None:
            problems.append(f"{key}: no value — ignored.")
            continue
        try:
            coerced = _coerce(tunable, value)
        except (TypeError, ValueError):
            problems.append(f"{key}: {value!r} is not a {tunable.kind} — ignored.")
            continue
        if tunable.kind != BOOL and float(coerced) != float(value):
            problems.append(
                f"{key}: {value} is outside {tunable.minimum}–{tunable.maximum}, "
                f"clamped to {coerced}.")
        cleaned[key] = coerced

    # Cross-field rule: the per-call wait is drawn from [MIN, MAX], so an inverted pair
    # would make random.uniform raise inside the worker's request loop.
    lo, hi = cleaned.get("REQUEST_DELAY_MIN"), cleaned.get("REQUEST_DELAY_MAX")
    if lo is not None and hi is not None and hi < lo:
        cleaned["REQUEST_DELAY_MIN"], cleaned["REQUEST_DELAY_MAX"] = hi, lo
        problems.append(
            f"Request delay min ({lo}) was above max ({hi}) — swapped.")

    # INVITE_CHECKS_PER_HOUR is a sub-budget inside RESOLVES_PER_HOUR; above it, it would
    # be a cap that never binds, which reads as protection that is not there.
    resolves, invites = cleaned.get("RESOLVES_PER_HOUR"), cleaned.get("INVITE_CHECKS_PER_HOUR")
    if resolves is not None and invites is not None and invites > resolves:
        cleaned["INVITE_CHECKS_PER_HOUR"] = resolves
        problems.append(
            f"Invite checks/hour ({invites}) cannot exceed resolves/hour ({resolves}) — "
            f"it is a sub-budget inside it. Lowered to {resolves}.")

    return cleaned, problems
