"""The labelling study: drawing the gold set, serving cards, recording verdicts.

Every analyst judges every channel in the cohort, independently. A contained experiment:
nothing here writes to `channels`, `crawl_tasks`, `intel` or `media`,
and nothing spends Telegram API budget — so the study cannot slow the crawl down or change
what it crawls. `CHANNEL_LABEL` exists precisely so this is not done through
`CHANNEL_RISK_OVERRIDE`, which writes the column that steers the frontier.
"""

from crawler.domain.policy import labelling
from crawler.domain.policy.permissions import Action, require


class CohortExists(Exception):
    """Raised when a redraw is attempted over a cohort that already holds labels."""


def build_cohort(actor, *, study, audit=None, total=1000, seed=0.42, force=False):
    """Draw the study's sample of channels, once. Returns the per-stratum tally.

    **Refusing to redraw is the point of this function.** A cohort drawn a second time is a
    different set of channels, so every verdict already made would be attached to a sample
    that no longer exists — and the ones that happened to survive the redraw would form a
    silently biased subset, because they are the rows two draws agreed on. The paper's whole
    claim rests on the sample being fixed before anyone looked at it. `force` exists only for
    rebuilding a cohort that nobody has labelled yet.
    """
    require(actor, Action.LABEL_COHORT_BUILD)

    existing = study.cohort_size()
    if existing and not force:
        raise CohortExists(
            f"a cohort of {existing} channels already exists; redrawing it would orphan "
            f"every label already made")

    tally = study.build_cohort(total=total, seed=seed)
    if audit is not None:
        audit.record(actor, Action.LABEL_COHORT_BUILD, outcome="ok",
                     detail={"total": sum(tally.values()), "seed": seed, "strata": tally})
    return tally


def assign_cohort(actor, *, study, labellers, core_size=labelling.CORE_SIZE,
                  replicas=labelling.REPLICAS, audit=None):
    """Divide the cohort between `labellers`. Returns the per-person tally.

    Admin-only, under the same Action that draws the sample: both decide what the study is
    made of. Re-running is safe and normal -- somebody joins, somebody leaves -- because an
    assignment is not evidence. The verdicts are, they live in a different table, and nothing
    here touches them. A labeller dropped from the plan keeps every judgement they made.
    """
    require(actor, Action.LABEL_COHORT_BUILD)

    size = study.cohort_size()
    if not size:
        raise CohortExists("there is no cohort to assign; draw the sample first")

    plan = labelling.plan_assignments(positions=range(size), labellers=labellers,
                                      core_size=core_size, replicas=replicas)
    study.assign(plan)
    tally = study.assignment_counts()
    if audit is not None:
        audit.record(actor, Action.LABEL_COHORT_BUILD, outcome="ok",
                     detail={"assigned": True, "labellers": sorted(set(labellers)),
                             "core_size": core_size, "replicas": replicas,
                             "per_person": {t["labelled_by"]: t["assigned"] for t in tally}})
    return tally


def assignment_summary(actor, *, study):
    """Who holds how many channels, and how far each of them has got.

    Readable by any labeller, not just an admin: somebody working through their own share can
    reasonably see whether a colleague has started, and it carries no channel data at all.
    """
    require(actor, Action.CHANNEL_LABEL)
    return study.assignment_counts()


def next_card(actor, *, study, protocol=labelling.PROGRESSIVE, rung=labelling.FIRST_RUNG):
    """The next channel for this analyst to judge. None when they are done.

    On the progressive pass the card carries only the `rung` most recent posts, because that
    is what the crawler reads at that budget — a reader shown a spread across the whole
    history is answering a different question from the classifier being compared with them.

    Every analyst walks the same channels in the same order; see `labelling.SHARED_ORDER`.

    The classifier's verdict is not in it. `labelling.redact` strips it in the repository, so
    a labeller cannot drift towards agreeing with the machine they are being used to check.
    """
    require(actor, Action.CHANNEL_LABEL)

    who = getattr(actor, "username", None)
    pending = study.next_channel(labeller=who, protocol=protocol)
    if pending is None:
        return None

    card = _card_at(study, pending["channel_id"], protocol, rung)
    if card is None:
        return None
    card["position"] = pending["position"]
    return card


def posts_at(actor, *, study, channel_id, rung):
    """The `rung` most recent posts of one channel — the reader asked to see further.

    A separate call rather than re-serving the whole card: stepping up must not change the
    channel, and re-running `next_card` would hand back whatever is now at the head of the
    queue if anything about the caller's state had moved on.
    """
    require(actor, Action.CHANNEL_LABEL)

    if not labelling.is_rung(rung):
        raise ValueError(f"{rung} is not one of {labelling.REVEAL_RUNGS}")
    return _card_at(study, channel_id, labelling.PROGRESSIVE, rung)


def _card_at(study, channel_id, protocol, rung):
    """One channel's card, cut to `rung` on the progressive pass and whole on the first."""
    card = study.card(channel_id,
                      recent=rung if protocol == labelling.PROGRESSIVE else None)
    if card is None:
        return None
    card["rung"] = rung if protocol == labelling.PROGRESSIVE else None
    card["next_rung"] = (labelling.next_rung(rung)
                         if protocol == labelling.PROGRESSIVE else None)
    return card


def review_card(actor, *, study, after_position=-1, protocol=labelling.FULL_WINDOW):
    """The next channel this analyst has already judged, with the verdict they gave.

    Same card, same redaction — the classifier's answer stays hidden on a revision too, or a
    labeller correcting a mistake would be corrected TOWARDS the machine they are checking.
    """
    require(actor, Action.CHANNEL_LABEL)

    who = getattr(actor, "username", None)
    judged = study.judged_channel(labeller=who, after_position=after_position,
                                  protocol=protocol)
    if judged is None:
        return None

    card = study.card(judged["channel_id"])
    if card is None:
        return None
    card["position"] = judged["position"]
    card["previous"] = judged["previous"]
    return card


def record_label(actor, *, study, channel_id, verdict, seconds=None, audit=None,
                 protocol=labelling.FULL_WINDOW, rung=None, messages_seen=None,
                 words_seen=None):
    """Store this analyst's judgement of one channel.

    Validation comes after the guard, deliberately: an unauthorised caller must be told they
    are not permitted, not handed a parse error implying the call would otherwise have worked.

    **Not audited per verdict.** A thousand audit rows saying "somebody pressed yes" would
    bury the rows that record something steering the crawl, and the verdict is already
    attributed, timed and durable in `research.channel_labels`. The cohort draw is audited;
    the judgements are the data.
    """
    require(actor, Action.CHANNEL_LABEL)

    if not labelling.is_verdict(verdict):
        raise ValueError(f"{verdict!r} is not one of {', '.join(labelling.VERDICTS)}")
    if protocol not in labelling.PROTOCOLS:
        raise ValueError(f"{protocol!r} is not one of {', '.join(labelling.PROTOCOLS)}")

    if protocol == labelling.PROGRESSIVE:
        if not labelling.is_rung(rung):
            raise ValueError(f"{rung} is not one of {labelling.REVEAL_RUNGS}")
        # Enforced here rather than in the page. A rule the screen holds applies only to
        # people who came through the screen, and this one decides what a `no` means.
        ok, why = labelling.may_answer(verdict, rung)
        if not ok:
            raise ValueError(why)

    who = getattr(actor, "username", None)
    return study.record(channel_id, labeller=who, verdict=verdict, seconds=seconds,
                        protocol=protocol, rung=rung, messages_seen=messages_seen,
                        words_seen=words_seen)


def undo_label(actor, *, study, protocol=labelling.FULL_WINDOW):
    """Remove this analyst's most recent verdict on `protocol`. Returns the channel, or None."""
    require(actor, Action.CHANNEL_LABEL)
    return study.undo(labeller=getattr(actor, "username", None), protocol=protocol)


def progress(actor, *, study, protocol=labelling.PROGRESSIVE):
    """How far the pass has got, where the labellers disagree, and where readers stopped."""
    require(actor, Action.CHANNEL_LABEL)
    return study.progress(labeller=getattr(actor, "username", None), protocol=protocol)
