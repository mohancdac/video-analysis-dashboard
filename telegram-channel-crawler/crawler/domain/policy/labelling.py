"""The rules of the labelling study: what a verdict may be, what a labeller may see,
and which stored messages get shown.

Written here rather than in the page because these are the choices a reviewer will ask
about, and a rule that lives in a React component cannot be tested or cited.
"""

# --- the question being answered ---------------------------------------------------------
#: The criterion, written down because it must be the same one for every labeller.
#:
#: **Scope is not part of the question.** A channel promoting an international casino is
#: `yes`, even though it is not what CDAC would act on: recognising international operators is
#: part of the remit, and whether a channel targets an Indian audience is already a separate
#: recorded fact (`channels.targets_india`). Folding the two into one button would destroy the
#: distinction — an out-of-scope casino and a crypto pump would both be `no`, and no later
#: query could tell them apart.
#:
#: Stated here rather than only on the screen because a criterion that lives in a React
#: component cannot be cited in the Methodology chapter, and because the first pass over the
#: cohort was made against an unwritten version of it: 46 channels whose titles name a casino
#: outright were judged `no`, which is correct under "would we act on this" and wrong under
#: the rule below.
CRITERION = (
    "Does this channel promote online money gaming: betting, casino, slots, poker, "
    "card or lottery games, sports or fantasy wagering, colour and crash prediction, or "
    "the sale of betting IDs?"
)

#: The cases that read as `yes` at a glance and are not. Each was a real confusion in the
#: first pass over the cohort.
NOT_MONEY_GAMING = (
    "cryptocurrency trading, OTC desks, airdrops and pump calls",
    "stock, forex and commodity tips",
    "general promotion, referral and earning schemes with no wager",
    "gaming as in video games, with nothing staked",
)

#: An international casino is in scope for the LABEL and out of scope for enforcement. Kept
#: apart deliberately — see CRITERION.
LANGUAGE_IS_NOT_THE_QUESTION = (
    "A Russian, Arabic or Chinese casino channel is still yes. Who it targets is recorded "
    "separately and is not what this button means."
)


# --- the verdict vocabulary --------------------------------------------------------------
YES = "yes"          # this channel promotes online money gaming
NO = "no"            # it does not
UNSURE = "unsure"    # there is not enough here to say

VERDICTS = (YES, NO, UNSURE)

#: `unsure` is a first-class answer and not a skip. 32 channels in the corpus hold zero
#: messages and 48 are media-only; forcing a yes or a no on those does not produce a label,
#: it produces noise that the study would then measure itself against. How often it is used
#: is a result in its own right -- it is the ceiling on what any classifier reading the same
#: evidence could achieve.


def is_verdict(value):
    """Whether `value` is one of the three answers. Anything else is refused."""
    return value in VERDICTS


# --- what the labeller must not see ------------------------------------------------------
#: Columns withheld from the labelling card, and why each one.
#:
#: The first group is the machine's own answer. A labeller who can see it drifts towards
#: agreeing with it, and the whole point of the gold set is to be independent of the
#: classifier the study evaluates. Showing it would put the circularity straight back in.
#:
#: `restricted` / `restriction_reason` is withheld for a different reason. A ban is real
#: independent evidence, but Telegram's reason text says `law (India)` on 23 channels, which
#: hands over the answer for exactly the rows that matter most. The study asks what the
#: messages tell a reader, so the ban stays out and the Methodology chapter says so.
WITHHELD = frozenset({
    "classifier_result",
    "risk_score",
    "classifier_reasons",
    "effective_classifier_result",
    "effective_risk_score",
    "manual_classifier_result",
    "manual_risk_score",
    "manual_risk_reason",
    "manual_risk_by",
    "niche_match",
    "targets_india",
    "india_signals",
    "restricted",
    "restriction_reason",
})


def redact(row):
    """`row` without anything in `WITHHELD`.

    Applied in the repository, not the view: a card assembled by some later caller must not
    be able to leak the classifier's answer by forgetting to filter.
    """
    return {k: v for k, v in dict(row).items() if k not in WITHHELD}


# --- which messages to show --------------------------------------------------------------
#: How many stored posts a card carries. Enough to read a channel's character, few enough to
#: judge in about twenty seconds. At 1,000 channels, every extra post is twenty more minutes.
SAMPLE_SIZE = 25


def sample_positions(total, size=SAMPLE_SIZE):
    """Indices of the posts to show, spread evenly across all `total` stored messages.

    **Evenly spread, not the newest.** The newest 25 posts describe this week. A channel that
    ran betting tips for a year and has since gone quiet reads as clean from its tail, and a
    channel that turned to betting last week reads as clean from its head. The study is about
    what the stored window says, so the card samples the whole of it.

    Deterministic, so two labellers looking at the same channel see the same posts and their
    disagreement is about judgement rather than about different evidence.
    """
    if total <= 0:
        return []
    if total <= size:
        return list(range(total))
    step = total / size
    return [min(total - 1, int(i * step)) for i in range(size)]


# --- the two protocols ------------------------------------------------------------------
#: The first pass: the whole stored window, 25 posts spread across it, one verdict. It answers
#: "what is this channel", and its labels are the reference everything else is scored against.
FULL_WINDOW = "full-window"

#: The second pass, and the one the study is actually about: the analyst starts with the five
#: most recent posts and asks for more only while they still cannot tell. What is recorded is
#: not the verdict alone but **the rung they were standing on when they reached it**.
#:
#: This measures the question directly. A fixed budget asks "how well do you judge on exactly
#: 100 messages", which nobody does; a reader stops the moment the evidence is conclusive. It
#: also removes a confound that a fixed-budget design cannot escape: with one analyst per
#: budget, person and budget are the same variable and no amount of analysis separates them.
#: Here every analyst runs every channel under one protocol and the budget is an OUTCOME.
PROGRESSIVE = "progressive"

PROTOCOLS = (FULL_WINDOW, PROGRESSIVE)

#: The reveal steps, identical to the machine ladder in `scripts/evidence_budget_ladder.py`.
#: Identical on purpose: the human curve and the classifier curve have to go on one chart, and
#: two nearly-matching sets of rungs is how they end up not comparable.
REVEAL_RUNGS = (5, 10, 25, 50, 100, 200, 300, 500, 700, 900, 1000)

FIRST_RUNG = REVEAL_RUNGS[0]
LAST_RUNG = REVEAL_RUNGS[-1]


def next_rung(rung):
    """The rung above `rung`, or None at the top."""
    for step in REVEAL_RUNGS:
        if step > rung:
            return step
    return None


def is_rung(value):
    return value in REVEAL_RUNGS


#: How far a labeller must read before `no` is accepted.
#:
#: **Yes and no are not symmetric, and this is where that shows up.** A yes has a natural
#: stopping point -- the first conclusive post. A no has none: absence cannot be proved, only
#: run out of. So every no is a censored observation, "I read this far and found nothing", and
#: a no at five messages carries almost no information while being the cheapest key to press.
#: Requiring 25 costs seconds and stops the cheap default from flooding the data.
MIN_RUNG_FOR_NO = 25


def may_answer(verdict, rung):
    """Whether `verdict` may be given from `rung`. Returns (ok, why-not)."""
    if verdict != NO:
        return True, None
    if rung < MIN_RUNG_FOR_NO:
        return False, (f"read at least {MIN_RUNG_FOR_NO} messages before ruling a channel out "
                       f"-- absence cannot be shown from {rung}")
    return True, None


# --- who judges what --------------------------------------------------------------------
#: How many channels EVERY labeller judges, at the head of the shared order.
#:
#: This is the part of the study that measures agreement, and it has to be the head of the
#: queue rather than a random subset: a labeller who stops half way through still shares their
#: whole run with everybody else. Scattered through the cohort, two people who each completed
#: 40% might overlap on almost nothing.
CORE_SIZE = 150

#: How many labellers each remaining channel goes to. One is coverage; two would double the
#: agreement sample at double the cost. The core is what agreement is measured on.
REPLICAS = 1


def plan_assignments(*, positions, labellers, core_size=CORE_SIZE, replicas=REPLICAS,
                     seed=20260903):
    """`{position: [labeller, ...]}` — who judges which cohort position.

    Deterministic given the same inputs and seed, so the paper can state how the work was
    divided and anybody can reconstruct it.

    **Dealt round-robin over a shuffled list, not drawn independently per channel.** An
    independent random draw per channel is the obvious reading of "assign it randomly" and it
    is the wrong one: with 850 channels over six people the load lands binomially, so somebody
    reliably gets forty more than somebody else for no reason anybody can see. Shuffling the
    channels and dealing them in turn keeps the randomness in *which* channels a person gets
    while making the counts differ by at most one.

    Raises ValueError rather than silently doing something odd when there is nobody to assign
    to, or when more replicas are asked for than there are people to supply them.
    """
    import random

    people = sorted(set(labellers))
    if not people:
        raise ValueError("no labellers to assign to")
    if replicas > len(people):
        raise ValueError(f"{replicas} replicas asked for but only {len(people)} labellers")

    ordered = sorted(positions)
    core, rest = ordered[:core_size], ordered[core_size:]

    plan = {position: list(people) for position in core}

    shuffled = list(rest)
    random.Random(seed).shuffle(shuffled)
    # The dealer index runs across the whole remainder rather than restarting per round, so
    # the fold at the end of a partial round lands on different people each time instead of
    # always on the first name alphabetically.
    for index, position in enumerate(shuffled):
        plan[position] = [people[(index * replicas + r) % len(people)]
                          for r in range(replicas)]
    return plan


# --- everybody judges everything ---------------------------------------------------------
#: There is no queue splitting, no reservation and no overlap subset. Every labeller works the
#: same 1,000 channels in the same order, and the study wants all of their answers.
#:
#: **The order being shared is the property that matters, and it is not obvious.** The first
#: design had two people working from opposite ends so they would finish sooner. That is the
#: right trade when the aim is coverage and wrong when the aim is agreement: two labellers who
#: each get half way through opposite ends of the queue share *no* channels at all, so the
#: agreement statistic has nothing to compute from. Walking one order means a labeller who
#: stops at 400 still agrees or disagrees with everybody else on all 400.
#:
#: A reservation would now be actively harmful for the same reason — it exists to stop two
#: people judging the same channel, and judging the same channel is the point.
SHARED_ORDER = True

#: How many independent judgements a channel needs before its agreement is worth reporting.
#: One is a label; two is the first point at which the label can be checked.
AGREEMENT_MIN_LABELLERS = 2
