"""Adding a seed channel.

Seeds define what a crawl is *about* — they are the roots the frontier expands from. Adding
one steers the whole run and spends shared API budget, so it is admin-only. An analyst who
wants one specific channel looked at uses CRAWL_REQUEST instead, which queues a single
re-fetch at a *higher* tier: that analyst is waiting on a page right now, whereas a seed is a
nomination for the crawl to work through.

Two things happen per seed, and they are deliberately separate:

* **The registry** (`crawl.seeds`, global) records that a human nominated this target — who,
  when, how many times, and what became of it. It survives runs, and it survives the channel
  being banned, which is exactly when reconstructing the history from live data fails.
* **The queue** (per-run `crawl_tasks`) gets the actual work, at `ADMIN_SEED` origin.

Keeping them apart means a re-submission is recorded as *known* even when it creates no new
task. The old code returned a bare "already known" and threw everything else away, so a
second analyst nominating the same channel was indistinguishable from a no-op — and nobody
could find out who had seeded it first, or whether it had ever resolved.

Returns `(ok, message)` rather than raising for a bad seed string: the message goes straight
to the operator who typed it, and an unparseable input is their typo, not an exception. A
refusal on *permission* does raise — that is a programming error at the call site, since the
view should not have offered the control.
"""

from crawler.domain.extraction import seeds as seed_kinds
from crawler.domain.extraction.seeds import parse_seed
from crawler.domain.policy.permissions import Action, require


def add_seed(actor, run, seed_input, *, seeds, registry=None, audit=None, note=None):
    """Validate, record and queue a seed in `run`. Returns (ok, message)."""
    require(actor, Action.SEED_ADD)

    try:
        target = parse_seed(seed_input)
    except ValueError as exc:
        return False, str(exc)

    known = registry.lookup(target) if registry is not None else None

    # Settled seeds are not re-queued: a target already resolved to a channel, or already
    # established not to be one, would only spend resolve budget confirming what is on file.
    # FAILED is deliberately not settled — a flood wait is worth another attempt, and treating
    # it as final would make a recoverable failure permanent.
    settled = bool(known and known.get("status") in seed_kinds.SETTLED)

    created = False if settled else seeds.queue(target)

    record = None
    if registry is not None:
        record, _was_new = registry.remember(target, actor=actor, campaign=run, note=note)

    if audit is not None:
        audit.record(actor, Action.SEED_ADD, outcome="ok", run=run,
                     target_platform="telegram", target_key=target.identifier,
                     detail={"kind": target.kind, "queued": created,
                             "input": seed_input,
                             "already_known": bool(known),
                             "times_submitted": (record or {}).get("times_submitted"),
                             "previous_status": (known or {}).get("status")})

    return True, _message(target, known, created, settled)


def _message(target, known, created, settled):
    """What to tell the operator, which is the whole point of the registry.

    "Already known" was the entire vocabulary before. It could mean the seed was queued
    yesterday, or crawled last month, or established to be a person rather than a channel —
    three situations calling for three different responses from whoever typed it.
    """
    if not known:
        # No registry record — either this is genuinely the first sighting, or the caller did
        # not pass a registry at all. The queue still knows whether it created work, so fall
        # back to what it says rather than claiming a seed was queued when it was not.
        if created:
            return f"Seed '{target.identifier}' ({target.kind}) queued."
        return (f"Seed '{target.identifier}' already known — not re-queued. Its priority was "
                f"raised if it was sitting in a lower tier.")

    who = known.get("first_added_by") or "someone"
    when = known.get("first_added_at")
    when_text = when.strftime("%d %b %Y") if hasattr(when, "strftime") else "earlier"
    status = known.get("status")

    if status == seed_kinds.RESOLVED:
        channel = known.get("resolved_channel_id")
        return (f"'{target.identifier}' was already seeded by {who} on {when_text} and "
                f"resolved to channel {channel}. Not re-queued.")
    if status == seed_kinds.NOT_A_CHANNEL:
        return (f"'{target.identifier}' was seeded by {who} on {when_text} and turned out not "
                f"to be a channel. Not re-queued.")
    if status == seed_kinds.FAILED:
        return (f"'{target.identifier}' was seeded by {who} on {when_text} and the resolve "
                f"failed ({known.get('last_error') or 'no detail'}). Queued again.")
    if created:
        return (f"'{target.identifier}' was already seeded by {who} on {when_text} but had no "
                f"open task. Queued again.")
    return (f"'{target.identifier}' was already seeded by {who} on {when_text} and is still "
            f"waiting. Submission recorded; its priority was raised if it needed it.")


__all__ = ["add_seed"]
