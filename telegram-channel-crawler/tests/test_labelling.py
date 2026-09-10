"""The labelling study: its rules, its guards, and the one property that keeps it contained.

The containment test is the important one here. This experiment lives inside a working
investigation system, and the way it could do damage is not dramatic — it is one INSERT into
`channels` written by somebody who reasonably thought a human verdict belongs there.
"""

import ast
import re
from pathlib import Path

import pytest

from crawler.application import channel_labelling_use_case as channel_labelling
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import labelling
from crawler.domain.policy.permissions import Action, NotAuthorized, can

REPO = Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence" \
    / "postgres" / "research" / "label_study_repository.py"

ADMIN = Analyst(analyst_id=1, username="admin", role=Role.ADMIN, display_name="admin")
ANALYST = Analyst(analyst_id=2, username="ana", role=Role.ANALYST, display_name="ana")


class Recorder:
    """A study repository that records calls instead of making them."""

    def __init__(self, size=0):
        self.calls = []
        self._size = size

    def cohort_size(self):
        self.calls.append(("cohort_size", ()))
        return self._size

    def build_cohort(self, **kw):
        self.calls.append(("build_cohort", kw))
        return {"gambling": 1}

    def next_channel(self, **kw):
        self.calls.append(("next_channel", kw))
        return None

    def judged_channel(self, **kw):
        self.calls.append(("judged_channel", kw))
        return None

    def record(self, channel_id, **kw):
        self.calls.append(("record", channel_id, kw))
        return 1

    def undo(self, **kw):
        self.calls.append(("undo", kw))
        return None

    def progress(self, **kw):
        self.calls.append(("progress", kw))
        return {}


# ------------------------------------------------------------------------- the containment
#: Anything that changes a row.
#:
#: Two SQL spellings of UPDATE name no table and are stripped before matching. `FOR UPDATE OF
#: c` takes a lock rather than writing, and `ON CONFLICT DO UPDATE SET` is the second half of
#: an upsert whose target is the INSERT INTO already counted. Left in, the first reported a
#: write to a table called `of` and the second to one called `set`.
WRITES = re.compile(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM)\s+([A-Za-z_][\w.]*)",
                    re.IGNORECASE)


def _sql_of(path):
    """Every string literal in `path`, joined. The SQL, without the prose around it."""
    tree = ast.parse(path.read_text())
    docstrings = {ast.get_docstring(n) for n in ast.walk(tree)
                  if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef))}
    return "\n".join(n.value for n in ast.walk(tree)
                     if isinstance(n, ast.Constant) and isinstance(n.value, str)
                     and n.value not in docstrings)


def _identifiers(path):
    """Every name, attribute and keyword argument in `path` — code, never comments."""
    tree = ast.parse(path.read_text())
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            found.add(node.id)
        elif isinstance(node, ast.Attribute):
            found.add(node.attr)
        elif isinstance(node, ast.keyword) and node.arg:
            found.add(node.arg)
        elif isinstance(node, ast.arg):
            found.add(node.arg)
    return found


def test_the_study_writes_only_to_its_own_schema():
    """Every write in the repository targets `research.`, and nothing else.

    **This is the safety property the whole experiment rests on.** The obvious home for a
    human verdict is `channels.manual_classifier_result`, and it must not go there: that
    column COALESCEs into the generated `effective_classifier_result`, which
    `schedule_new_targets` gates crawl expansion on. A thousand study judgements written
    through the ordinary override path would silently re-steer the live crawl — opening some
    channels' references and shutting others — with nothing anywhere recording that an
    experiment had done it.

    A check over the SQL rather than a mocked call, because what is being asserted is that no
    such statement exists to be called in the first place. The strings are pulled with `ast`
    rather than read off the file: this module's own prose says the words "UPDATE" and "set",
    and a text scan reported those as writes to tables named `of` and `set`.
    """
    sql = re.sub(r"\bFOR\s+UPDATE\s+OF\s+\w+|\bDO\s+UPDATE\s+SET\b", " ",
                 _sql_of(REPO), flags=re.IGNORECASE)
    targets = {m.group(1).lower() for m in WRITES.finditer(sql)}
    # `UPDATE research.label_cohort t` and the CTE alias forms both reduce to the table name.
    stray = {t for t in targets if not t.startswith("research.")}
    assert stray == set(), (
        f"the labelling repository writes to {sorted(stray)}. Every write must target the "
        "research schema; a verdict in `channels` steers the live crawl.")


def test_no_use_case_here_can_touch_the_crawl():
    """The study's use cases take a study repository and nothing else.

    A `tasks=` or `channels=` argument appearing here would be the first step towards the
    experiment queueing work or rewriting a classification, so the absence is pinned.

    Identifiers only, not prose — the module's docstring names the very tables it must not
    touch, in the course of explaining why it does not touch them.
    """
    names = _identifiers(Path(__file__).resolve().parents[1] / "crawler" / "application"
                         / "channel_labelling_use_case.py")
    forbidden = {"tasks", "seeds", "channels", "rescore", "reclassify",
                 "manual_classifier_result", "classifier_result"}
    assert names & forbidden == set(), (
        f"channel_labelling.py names {sorted(names & forbidden)}; the study must not reach "
        "the crawl")


# ------------------------------------------------------------------------------ the guards
@pytest.mark.parametrize("call", [
    lambda repo: channel_labelling.next_card(None, study=repo),
    lambda repo: channel_labelling.record_label(None, study=repo, channel_id=1, verdict="yes"),
    lambda repo: channel_labelling.undo_label(None, study=repo),
    lambda repo: channel_labelling.progress(None, study=repo),
    lambda repo: channel_labelling.build_cohort(None, study=repo),
])
def test_an_unauthenticated_caller_never_reaches_the_repository(call):
    """A check that fires after the write is decoration."""
    repo = Recorder()
    with pytest.raises(NotAuthorized):
        call(repo)
    assert repo.calls == []


def test_an_analyst_may_label_but_may_not_redraw_the_sample():
    """Labelling needs more than one person; the sample is the study's foundation.

    Re-drawing it mid-way would orphan every label already made, so it stays admin-only.
    """
    assert can(Role.ANALYST, Action.CHANNEL_LABEL)
    assert not can(Role.ANALYST, Action.LABEL_COHORT_BUILD)
    assert can(Role.ADMIN, Action.LABEL_COHORT_BUILD)


def test_a_service_client_may_not_label():
    """A sister project's token must not be able to write into the gold set."""
    assert not can(Role.SERVICE, Action.CHANNEL_LABEL)
    assert not can(Role.SERVICE, Action.LABEL_COHORT_BUILD)


def test_a_redraw_over_an_existing_cohort_is_refused():
    repo = Recorder(size=1000)
    with pytest.raises(channel_labelling.CohortExists):
        channel_labelling.build_cohort(ADMIN, study=repo)
    assert [c[0] for c in repo.calls] == ["cohort_size"], "it must not have drawn anything"


def test_force_redraws_only_when_asked():
    repo = Recorder(size=1000)
    channel_labelling.build_cohort(ADMIN, study=repo, force=True)
    assert "build_cohort" in [c[0] for c in repo.calls]


def test_a_bad_verdict_is_refused_after_the_guard_not_before():
    """The refusal an unauthorised caller gets must be about permission, not about parsing —
    a parse error implies the call would otherwise have worked."""
    repo = Recorder()
    with pytest.raises(NotAuthorized):
        channel_labelling.record_label(None, study=repo, channel_id=1, verdict="nonsense")
    with pytest.raises(ValueError):
        channel_labelling.record_label(ANALYST, study=repo, channel_id=1, verdict="nonsense")
    assert repo.calls == [], "neither refusal may reach the repository"


# ------------------------------------------------------------------------------ the policy
def test_the_classifier_s_answer_is_never_on_the_card():
    """The gold set exists to be independent of the classifier the study evaluates.

    A labeller who can see the machine's verdict drifts towards agreeing with it, which puts
    the circularity the study exists to remove straight back in.
    """
    row = {"title": "x", "username": "y", "description": "z",
           "classifier_result": "High Risk (Gambling)", "risk_score": 85,
           "effective_classifier_result": "High Risk (Gambling)",
           "manual_classifier_result": None, "niche_match": 1, "targets_india": True,
           "restricted": True, "restriction_reason": "law (India)"}
    clean = labelling.redact(row)
    assert set(clean) == {"title", "username", "description"}


def test_a_ban_is_withheld_because_it_gives_the_answer_away():
    """23 channels carry `law (India)`. Showing that hands over exactly the rows that matter
    most, and the study asks what the MESSAGES say."""
    assert "restricted" in labelling.WITHHELD
    assert "restriction_reason" in labelling.WITHHELD


def test_the_sample_spreads_across_the_whole_window():
    """The newest 25 posts describe this week, not the channel."""
    positions = labelling.sample_positions(300)
    assert len(positions) == labelling.SAMPLE_SIZE
    assert positions[0] == 0
    assert positions[-1] > 250, "the sample must reach the old end of the window"
    assert positions == sorted(positions)
    assert len(set(positions)) == len(positions), "no post may be shown twice"


@pytest.mark.parametrize("total", [0, 1, 5, 24, 25, 26, 1000, 158217])
def test_the_sample_is_in_range_and_deterministic(total):
    """Two labellers judging one channel must see the same evidence, or their disagreement is
    about different posts rather than about judgement."""
    first = labelling.sample_positions(total)
    assert first == labelling.sample_positions(total)
    assert len(first) == min(total, labelling.SAMPLE_SIZE)
    assert all(0 <= p < total for p in first)


def test_unsure_is_a_verdict_and_not_a_skip():
    """32 channels hold zero messages and 48 are media-only. Forcing a binary there does not
    produce a label, it produces noise the study would measure itself against."""
    assert labelling.UNSURE in labelling.VERDICTS
    assert labelling.is_verdict("unsure")
    assert not labelling.is_verdict("skip")
    assert not labelling.is_verdict("")
    assert not labelling.is_verdict(None)


def test_every_labeller_walks_the_same_order():
    """One shared order, so a partial run is still comparable.

    The first design split the queue — one labeller from the front, one from the back, to
    finish sooner. That is the right trade for coverage and the wrong one for agreement: two
    people who each get half way through opposite ends share NO channels, so the agreement
    statistic has nothing to compute from. Pinned in the SQL because the failure is invisible
    until the analysis.
    """
    sql = _sql_of(REPO)
    assert "ORDER BY c.position" in sql, "the queue must be walked in cohort order"
    # Only the cohort order is pinned. `undo` legitimately orders its own rows newest-first.
    assert "c.position DESC" not in sql, (
        "no labeller may be served the cohort in a different order")


def test_nothing_is_handed_out_exclusively():
    """A reservation stops two people judging the same channel, and that is now the point.

    Every analyst judges every channel, so a claim would block the duplicate judgement the
    study is collecting.
    """
    source = REPO.read_text()
    for gone in ("claimed_by", "claimed_until", "SKIP LOCKED", "FOR UPDATE"):
        assert gone not in source, (
            f"{gone!r} is still in the repository; nothing may be reserved now that every "
            "labeller judges every channel")


def test_agreement_is_reported_against_the_channels_that_can_disagree():
    """"12 disagreements out of 40 double-judged" and "out of 1,000" are different findings,
    and the second reads as agreement when it is mostly absence of a second opinion."""
    sql = _sql_of(REPO)
    assert "comparable" in sql
    assert "labellers >= %(min)s" in sql, (
        "the disagreement count needs the two-or-more denominator beside it")
    assert labelling.AGREEMENT_MIN_LABELLERS == 2


# --------------------------------------------------------------------------- the criterion
def test_the_criterion_has_one_definition_and_the_page_does_not_hold_it():
    """Several people answer this question independently.

    A screen carrying its own copy of the wording is a second definition of the study's
    central variable, and the two would drift silently — the labels would still look like
    answers to one question. The first pass over this cohort was made against an UNWRITTEN
    criterion and produced 46 labels that contradict the one now stated; that is the failure
    this indirection exists to stop repeating.
    """
    assert labelling.CRITERION.strip().endswith("?")
    page = (Path(__file__).resolve().parents[1] / "web" / "src" / "pages" / "labelling"
            / "Criterion.tsx")
    if page.is_file():
        source = page.read_text()
        assert "progress.criterion" in source, "the page must render the served criterion"
        # The distinctive words of the rule itself, not the general subject.
        for word in ("slots", "wagering", "lottery"):
            assert word not in source.lower(), (
                f"{page.name} spells out the criterion ({word!r}). Serve it from "
                "domain/policy/labelling instead.")


def test_scope_is_not_folded_into_the_verdict():
    """An international casino is `yes`, even though it is not what CDAC would act on.

    Folding "would we act on this" into the button destroys a distinction nothing else can
    recover: an out-of-scope casino and a crypto pump would both be `no`, and no later query
    could tell them apart. Who a channel targets is already a separate recorded fact
    (`channels.targets_india`).
    """
    assert "targets_india" in labelling.LANGUAGE_IS_NOT_THE_QUESTION or \
           "targets" in labelling.LANGUAGE_IS_NOT_THE_QUESTION.lower() or \
           "separately" in labelling.LANGUAGE_IS_NOT_THE_QUESTION
    assert "yes" in labelling.LANGUAGE_IS_NOT_THE_QUESTION.lower()
    # Crypto is the confusion that produced the most wrong labels in the first pass.
    assert any("crypto" in case for case in labelling.NOT_MONEY_GAMING)


def test_a_review_card_is_redacted_exactly_like_a_fresh_one():
    """A revision corrected TOWARDS the classifier is worse than no revision at all."""
    source = (Path(__file__).resolve().parents[1] / "crawler" / "presentation" / "api"
              / "routes" / "research.py").read_text()
    # `def _card_json(card):` contains the call spelling, so the definition is matched too.
    assert source.count('"card": _card_json(card)') == 3, (
        "the queue, the review walk and the reveal must render through the one function")
    assert source.count("def _card_json") == 1


def test_review_serves_only_the_caller_s_own_labels():
    """A labeller revising somebody else's verdict would silently overwrite an independent
    judgement, which is the one thing the agreement statistic cannot survive."""
    sql = _sql_of(REPO)
    assert "l.labelled_by = %(who)s" in sql
    assert "c.position > %(after)s" in sql, "the review walk must be a forward cursor"


# ------------------------------------------------------- the progressive pass (the study)
def test_the_rungs_match_the_machine_ladder():
    """The human curve and the classifier curve go on one chart.

    Two nearly-matching sets of rungs is how they end up not comparable, and the mismatch is
    invisible until somebody tries to plot them together.
    """
    ladder = (Path(__file__).resolve().parents[1] / "scripts"
              / "evidence_budget_ladder.py").read_text()
    assert "LADDER = labelling.REVEAL_RUNGS" in ladder, (
        "the machine ladder must take the rungs from the policy, not restate them")
    assert labelling.REVEAL_RUNGS == (5, 10, 25, 50, 100, 200, 300, 500, 700, 900, 1000)


def test_the_ladder_climbs_and_stops():
    assert labelling.next_rung(5) == 10
    assert labelling.next_rung(300) == 500
    assert labelling.next_rung(labelling.LAST_RUNG) is None
    assert labelling.FIRST_RUNG == 5


def test_a_no_needs_more_reading_than_a_yes():
    """Yes and no are not symmetric, and the asymmetry is the study's central point.

    A yes has a natural stopping point -- the first conclusive post. A no has none: absence
    cannot be proved, only run out of. So a no at five messages carries almost no information
    while being the cheapest key to press, and it would flood the data if allowed.
    """
    ok, why = labelling.may_answer(labelling.NO, 5)
    assert not ok and "absence" in why
    assert labelling.may_answer(labelling.NO, labelling.MIN_RUNG_FOR_NO)[0]
    # A yes is accepted from the very first rung. That is the measurement, not a loophole.
    assert labelling.may_answer(labelling.YES, 5)[0]
    assert labelling.may_answer(labelling.UNSURE, 5)[0]


def test_the_early_no_is_refused_by_the_use_case_not_the_page():
    """A rule the screen holds applies only to people who came through the screen."""
    repo = Recorder()
    with pytest.raises(ValueError, match="absence"):
        channel_labelling.record_label(
            ANALYST, study=repo, channel_id=1, verdict="no",
            protocol=labelling.PROGRESSIVE, rung=5, messages_seen=5, words_seen=40)
    assert repo.calls == [], "a refused verdict must not reach the repository"


def test_a_progressive_verdict_must_name_a_real_rung():
    repo = Recorder()
    with pytest.raises(ValueError, match="not one of"):
        channel_labelling.record_label(
            ANALYST, study=repo, channel_id=1, verdict="yes",
            protocol=labelling.PROGRESSIVE, rung=77)
    assert repo.calls == []


def test_the_two_protocols_are_never_pooled():
    """The first pass read the whole window; the second reads upward and stops. They answer
    different questions, and one median over both would describe neither."""
    assert labelling.FULL_WINDOW in labelling.PROTOCOLS
    assert labelling.PROGRESSIVE in labelling.PROTOCOLS
    schema = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "research" / "schema.py").read_text()
    assert "UNIQUE (channel_id, labelled_by, protocol)" in schema, (
        "one analyst judging a channel under both protocols is two observations")
    sql = _sql_of(REPO)
    assert "protocol = %(protocol)s" in sql, "every read must be scoped to one protocol"


def test_stepping_up_cannot_change_the_channel():
    """`/posts` serves more of the channel already on screen.

    Re-running the queue would hand back whatever is now at its head, swapping the channel
    under the reader mid-judgement and attaching their verdict to the wrong one.
    """
    source = (Path(__file__).resolve().parents[1] / "crawler" / "presentation" / "api"
              / "routes" / "research.py").read_text()
    assert "async def posts(" in source
    assert "channel_id: int = Query(...)" in source, (
        "the caller names the channel; the server must not pick one")


def test_a_channel_that_ran_out_is_not_a_channel_that_did_not_help():
    """`rung` is what was asked for and `messages_seen` is what existed.

    A row where they differ is evidence that there was nothing further to read, never
    evidence that reading further would not have helped. Pooling those two would understate
    the value of depth on exactly the channels the crawl caps.
    """
    schema = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "research" / "schema.py").read_text()
    assert "rung          INT," in schema and "messages_seen INT," in schema
    reveal = (Path(__file__).resolve().parents[1] / "web" / "src" / "pages" / "labelling"
              / "RevealBar.tsx")
    if reveal.is_file():
        assert "exhausted" in reveal.read_text(), (
            "the page must distinguish running out from reaching the top of the ladder")


# ------------------------------------------------------------------------ dividing the work
def test_the_load_is_dealt_not_drawn():
    """"Assign it randomly" has an obvious reading that is the wrong one.

    Drawing independently per channel lands the load binomially, so over 850 channels and six
    people somebody reliably ends up with forty more than somebody else for no reason anybody
    can see. Shuffling the channels and dealing them in turn keeps the randomness in WHICH
    channels a person gets while holding the counts to within one of each other.
    """
    people = [f"p{i}" for i in range(6)]
    plan = labelling.plan_assignments(positions=range(1000), labellers=people)
    load = {p: 0 for p in people}
    for assigned in plan.values():
        for who in assigned:
            load[who] += 1
    assert max(load.values()) - min(load.values()) <= 1, load


def test_the_shared_core_is_the_head_of_the_queue():
    """Agreement is measured on the channels everybody judges, so they must be the FIRST
    channels everybody judges. Scattered through the cohort, two labellers who each got 40%
    of the way through might overlap on almost nothing, and the statistic would be computed
    from whatever they happened to share."""
    plan = labelling.plan_assignments(positions=range(1000), labellers=["a", "b", "c"])
    shared = sorted(p for p, who in plan.items() if len(who) == 3)
    assert shared == list(range(labelling.CORE_SIZE))


def test_the_plan_is_reproducible():
    """The paper states how the work was divided; anyone must be able to reconstruct it."""
    a = labelling.plan_assignments(positions=range(500), labellers=["x", "y"])
    b = labelling.plan_assignments(positions=range(500), labellers=["y", "x"])
    assert a == b, "the plan must not depend on the order the names arrived in"


def test_nobody_can_be_assigned_when_there_is_nobody():
    with pytest.raises(ValueError):
        labelling.plan_assignments(positions=range(10), labellers=[])
    with pytest.raises(ValueError):
        labelling.plan_assignments(positions=range(10), labellers=["a"], replicas=2)


def test_dividing_the_cohort_is_admin_only_and_never_reaches_a_verdict():
    """Re-running is normal — somebody joins, somebody leaves — and must never cost a label."""
    repo = Recorder(size=1000)
    with pytest.raises(NotAuthorized):
        channel_labelling.assign_cohort(ANALYST, study=repo, labellers=["a", "b"])
    assert repo.calls == []
    source = (Path(__file__).resolve().parents[1] / "crawler" / "adapters" / "persistence"
              / "postgres" / "research" / "label_study_repository.py").read_text()
    assign = source[source.index("    def assign(self, plan):"):]
    assign = assign[:assign.index("\n    def ")]
    assert "channel_labels" not in assign, (
        "assigning work must not touch the verdicts; a labeller dropped from the plan keeps "
        "every judgement they made")


def test_an_empty_assignment_table_does_not_empty_everyones_queue():
    """Before the work is divided, the whole cohort is everybody's. A queue that filtered on
    assignments unconditionally would show every labeller as finished on day one."""
    sql = _sql_of(REPO)
    assert "NOT EXISTS (SELECT 1 FROM research.label_assignments)" in sql


def test_no_loose_per_cent_sign_survives_in_the_sql():
    """psycopg2 scans the whole query string for placeholders, SQL comments included.

    A per-cent sign written in prose inside a comment is read as a positional format, and the
    call dies with "argument formats can't be mixed" — an error that points at the query and
    never at the sentence in it. Cost a debugging round; pinned so it cannot come back.
    """
    import ast as _ast
    import re as _re
    tree = _ast.parse(REPO.read_text())
    for node in _ast.walk(tree):
        if not (isinstance(node, _ast.Constant) and isinstance(node.value, str)):
            continue
        for hit in _re.finditer(r"%(?![(%s])", node.value):
            context = node.value[max(0, hit.start() - 40):hit.start() + 20]
            raise AssertionError(f"loose per-cent sign in SQL: ...{context}...")
