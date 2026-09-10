"""Which discovered references are worth spending API budget on, and in what order.

The most consequential rule in the crawler. Username resolution is Telegram's most
rate-limited operation and roughly 92% of discovered handles are one-off tags — mostly
people, not channels — so resolving everything wastes the budget that finds real targets and
earns flood waits on the accounts.

Lifted out of `schedule_new_targets`, where it sat inside a function that also ran the
gathering query. The rules were already pure Python; only their location was wrong. Now the
decision that governs how the crawl spends itself can be read in one place and tested
exhaustively without a database.

**Ordering rationale, which is not obvious.** Public @handles rank *above* private invites.
An invite still needs a ban-prone `CheckChatInvite` followed by a join, so a cheap public win
should never queue behind one. And a bare one-off @mention is deferred rather than dropped:
promoting those on first sighting was tried and reverted — a single High-Risk broadcast
channel that trades Telegram handles produced 35 junk targets (aaaa, bbbb, john, winter) on
its own. A t.me *link* is a deliberate channel share and does promote immediately; a bare
mention is usually somebody tagging a person.
"""

from dataclasses import dataclass

# ------------------------------------------------------------------------------- origin
# *Who asked for this work*, which is independent of how good the evidence for it is. One
# integer used to carry both, and the result was that a channel an admin deliberately typed
# in ranked below a t.me link the crawler happened to trip over — SEED was 2, PUBLIC_LINK 3,
# and the hand-add path did not even go through this module, so a typed seed entered at 0,
# behind every one of the 929 pending fetches and 2289 pending discovered resolves.
#
# Modelled on interrupt levels: the level says who raised it and dominates; the payload's own
# ranking only orders work at the same level. `origin` sorts first in the claim ordering, so
# any human-requested task outranks any amount of crawl-discovered evidence.
ANALYST_REQUEST = 30    # someone is working this channel right now and waiting on it
ADMIN_SEED = 20         # a human chose this target and is steering the crawl with it
DISCOVERED = 10         # the crawl found it by itself

ORIGINS = (ANALYST_REQUEST, ADMIN_SEED, DISCOVERED)

ORIGIN_LABELS = {
    ANALYST_REQUEST: "requested by an analyst",
    ADMIN_SEED: "seeded by an admin",
    DISCOVERED: "found by the crawl",
}

# ----------------------------------------------------------------------------- evidence
# How strong the case for this *particular* target is, used to order work within one origin.
# Higher is claimed first (see CrawlTaskRepository.claim_next_task's ORDER BY).
BACKUP_SUCCESSOR = 3
PUBLIC_LINK = 3
CORROBORATED_MENTION = 2
SEED = 2
PRIVATE_INVITE = 1

#: Returned instead of a priority when a candidate should not be queued yet.
DEFER = None


def origin_for(is_seed=False, is_analyst_request=False):
    """Which origin tier work belongs to.

    Deliberately takes flags rather than reading a task: the caller knows why it is creating
    work, and inferring it afterwards is what produced the current state — `is_seed` is
    derived from `from_channel IS NULL`, which is a guess that happens to be right rather
    than a record of intent.
    """
    if is_analyst_request:
        return ANALYST_REQUEST
    if is_seed:
        return ADMIN_SEED
    return DISCOVERED


def inherits(origin):
    """The origin that follow-on work *on the same target* should carry.

    **Origin propagates.** A seed resolves and immediately spawns a `FETCH_HISTORY` task; if
    that child reverts to DISCOVERED the seed is resolved promptly and then its fetch waits
    behind everything again. The bug would appear fixed for about a day, which is the worst
    kind of fixed.

    This is the *same channel* at a later stage, so there is no decay — see
    `inherited_origin` for work on a channel discovered *from* this one.
    """
    return origin if origin in ORIGINS else DISCOVERED


#: How much a lead weakens per hop away from it. With ADMIN_SEED at 20 and DISCOVERED at 10,
#: a seed's halo covers roughly four hops before it merges into ordinary crawling.
#:
#: Four is a judgement about how these networks are actually shaped: hops one to three are
#: usually the operator's own estate — backup channels, sister channels, their promo feeds —
#: and past that you are in the general ecosystem, where a seed's claim is not special.
ORIGIN_DECAY = 3


def inherited_origin(source_origin):
    """The tier for work discovered *from* a channel that was itself crawled at
    `source_origin`.

    Decays rather than inheriting, and that is the whole point. Full inheritance would mean
    that within a few hops everything is ADMIN_SEED and the tier stops distinguishing
    anything — a seed's reachable network in a gambling graph is effectively the entire
    connected component. Decay bounds the halo without needing a hop counter or a budget.

    Resetting to DISCOVERED instead — which is what happened before this existed — crawls the
    seed and then abandons it, sending its neighbours to the back of a queue thousands deep.
    That is the opposite of how an investigation works: you follow the lead outward, and your
    attention falls off with distance rather than vanishing after one step.

    Baked in at task-creation time so the claim ordering stays a plain ORDER BY with no depth
    arithmetic in the hot query.
    """
    # Intermediate values are ordinary: a seed's neighbour sits at 17 and is neither in
    # ORIGINS nor wrong. Only the absence of a source needs special handling.
    if source_origin is None:
        return DISCOVERED
    return max(DISCOVERED, int(source_origin) - ORIGIN_DECAY)

#: Classifier results that make a channel a valid expansion *source*. Gray-band crypto is
#: demoted to "Crypto (non-gambling)" by the classifier, so gating on these labels expands
#: only from genuine gambling channels rather than the crypto graph they cross-promote.
GAMBLING_CLASSES = ("High Risk (Gambling)", "Medium Risk")
HIGH_RISK_ONLY = ("High Risk (Gambling)",)

#: Observation types that can become crawl work at all.
CRAWLABLE_OBS_TYPES = ("PUBLIC_USERNAME", "PRIVATE_INVITE")

#: At or above this EXPAND_MIN_RISK, only High Risk channels may act as expansion sources.
STRICT_EXPANSION_THRESHOLD = 60

MIN_CORROBORATING_OBSERVERS = 2


def expandable_classes(expand_min_risk):
    """Classifier results allowed to act as an expansion source at this threshold.

    30 expands from High + Medium risk; 60 restricts to High risk only.
    """
    try:
        threshold = int(expand_min_risk)
    except (TypeError, ValueError):
        threshold = 30
    return list(HIGH_RISK_ONLY if threshold >= STRICT_EXPANSION_THRESHOLD
                else GAMBLING_CLASSES)


@dataclass(frozen=True)
class Candidate:
    """An unresolved reference and the facts the frontier decides on.

    Assembled by the adapter from one row of the gathering query. Frozen because a decision
    must not be able to edit the evidence it is made from.
    """

    identifier: str
    is_invite: bool = False
    observers: int = 0
    has_link: bool = False
    is_seed: bool = False
    from_onniche: bool = False

    @property
    def key(self):
        """Lowercased identifier, as the promotion and observation tables store it."""
        return (self.identifier or "").lower()


def passes_niche_gate(candidate):
    """Whether this reference may expand the crawl at all.

    A reference seen *only* from off-niche channels is recorded but never crawled — that is
    what stops the frontier drifting into the crypto and general-interest graph those
    channels cross-promote. Nothing is lost permanently: if a gambling channel later cites
    the same target, `from_onniche` flips and it promotes then.
    """
    return bool(candidate.is_seed or candidate.from_onniche)


def decide_niche(*, judged, enforce):
    """Whether to crawl a channel, from a `NameJudge`'s reading of its name.

    `judged` is True, False, or **None for no opinion**. The caller obtains it; this decides
    what it means, which is the split `frontier` uses everywhere: the adapter runs the query,
    the policy decides.

    **No opinion means skip, and that is a real cost worth being clear about.** There used to
    be a keyword list to fall back on; it was removed on 2026-09-02 because 76% of confirmed
    gambling channels were invisible to it, so it was rejecting the channels this gate exists
    to catch. With it gone there is no second reading, and a model that cannot answer means a
    channel not crawled.

    The alternative was considered and is worse. Treating no opinion as *crawl* spends
    `INVITE_CHECKS_PER_HOUR` — five an hour, and the most ban-prone call the crawler makes —
    on whatever happened to arrive while the model was down, and a flood wait costs hours
    rather than one channel.

    What makes this survivable is that it is **not silent**: the adapter retries before
    reporting no opinion, every one is counted and logged, and a worker stops rather than
    crawl on past `NAME_GATE_UNDECIDED_LIMIT` of them. A crawl that quietly stops expanding is
    the failure this design is most likely to cause, so it is the one made loudest.

    `enforce` is the global switch and wins over both, as it always did.
    """
    if not enforce:
        return True
    return judged is True


def priority_for(candidate, backup_flagged=()):
    """The priority to queue `candidate` at, or DEFER to leave it for now.

    `backup_flagged` is the set of lowercased identifiers some channel named as its own
    backup or successor.
    """
    # Checked first, and deliberately ranked with t.me links. A successor is normally named
    # ONCE, as a bare @mention — so the corroboration rule below would defer it forever, and
    # by the time a second channel cites it the original is banned and the trail is cold.
    # Naming a channel as your backup is at least as deliberate a share as linking it, and
    # far more time-critical.
    if candidate.key in set(backup_flagged or ()):
        return BACKUP_SUCCESSOR

    # Invites before the cheap public paths would let a corroborated invite jump a public
    # handle, so this is checked before has_link/observers rather than after.
    if candidate.is_invite:
        return PRIVATE_INVITE

    if candidate.has_link:
        return PUBLIC_LINK                    # public channel via t.me link — one call, no join

    if (candidate.observers or 0) >= MIN_CORROBORATING_OBSERVERS:
        return CORROBORATED_MENTION           # several channels cite it — likely a real hub

    if candidate.is_seed:
        return SEED                           # operator-chosen, so a fresh crawl bootstraps

    return DEFER                              # one-off bare @mention: wait for a second sighting


def decide(candidates, backup_flagged=()):
    """(identifier, priority) for every candidate worth queueing, deferrals dropped.

    Order follows the input so the caller's query ordering is preserved and the result is
    reproducible — a set would make two runs over the same data insert in different orders.
    """
    flagged = set(backup_flagged or ())
    decisions = []
    for candidate in candidates:
        if not passes_niche_gate(candidate):
            continue
        priority = priority_for(candidate, flagged)
        if priority is DEFER:
            continue
        decisions.append((candidate.identifier, priority))
    return decisions


def explain(candidate, backup_flagged=()):
    """Why a candidate got the priority it did. For the UI and for debugging a crawl.

    Kept beside the rules rather than in a view: an explanation that can drift from the
    decision it describes is worse than none.
    """
    if not passes_niche_gate(candidate):
        return "deferred — only referenced by off-niche channels"
    if candidate.key in set(backup_flagged or ()):
        return f"priority {BACKUP_SUCCESSOR} — named as a backup/successor channel"
    if candidate.is_invite:
        return f"priority {PRIVATE_INVITE} — private invite, needs a ban-prone join"
    if candidate.has_link:
        return f"priority {PUBLIC_LINK} — shared as a t.me link"
    if (candidate.observers or 0) >= MIN_CORROBORATING_OBSERVERS:
        return (f"priority {CORROBORATED_MENTION} — mentioned by "
                f"{candidate.observers} channels")
    if candidate.is_seed:
        return f"priority {SEED} — operator-chosen seed"
    return "deferred — single bare mention, waiting for corroboration"


# ----------------------------------------------------------------- why a target is not queued
#: What each `resolved_non_channels.kind` means, in words an analyst can act on.
#:
#: The skip-list is the crawl's memory of "do not spend another resolve on this", and it is
#: what stops a dead handle costing an API call on every pass. It is also, deliberately,
#: **terminal** — which makes it the one place a wrong entry is permanent.
#:
#: That happened. A launch queued an invite hash without recording its kind, the worker read
#: it as a username, `get_entity` answered "no user has that username", and the permanent-error
#: path wrote `dead`. The channel behind a perfectly good invite became unreachable from the
#: console, and the page reported it as "established not to be a channel" -- which is what
#: `dead` is usually shorthand for and was, here, a confident wrong answer about a live
#: channel. So: each kind says what it actually means, `dead` says it might have been transient,
#: and a launch may overrule it deliberately (see `application/launch_investigation.launch`).
SETTLED_REASONS = {
    "dead": ("an earlier resolve failed permanently, so it was skip-listed. That covers a "
             "handle nobody holds and an expired invite -- but also a failure that was only "
             "temporary, or a bug"),
    "user": "it resolved to a Telegram user, not a channel",
    "bot": "it resolved to a bot, and bots are recorded but never crawled",
    "other": "it resolved to something that is not a channel and cannot be crawled",
    "invite_member": "this invite was already followed and its channel is on file",
    "invite_join_queued": "this invite was checked and a join was queued for it",
    "invite_skipped": ("this invite was checked and not followed -- either the channel "
                       "approves join requests by hand, or it did not match the crawl's niche"),
}

#: Kinds that are a *decision about the target itself* rather than a record of one attempt.
#: Re-checking these spends an API call to be told what is already known, so the page says so
#: rather than offering a retry as though it were free.
SETTLED_FIRMLY = ("user", "bot", "other", "invite_member")


def settled_reason(kind):
    """Why an identifier will not be queued, in one readable clause.

    An unknown kind is reported as itself rather than guessed at: a vocabulary that grows
    without this map should read as unfamiliar, not as one of the meanings listed above.
    """
    reason = SETTLED_REASONS.get(kind)
    if reason is None:
        return f"it was skip-listed earlier as '{kind}'"
    return reason


def is_worth_rechecking(kind):
    """Whether asking Telegram again could plausibly give a different answer.

    True for `dead` and the invite dispositions: a failure can be transient, an approval can be
    granted, and a different account may already be a member where the one that checked was
    not. False where the answer is about what the target *is*.
    """
    return kind not in SETTLED_FIRMLY
