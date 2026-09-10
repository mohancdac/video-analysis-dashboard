"""Launching an investigation against one channel, crawled or not.

Fakes throughout — the use case takes repositories and never opens a connection, which is what
lets these run in milliseconds. The guard tests assert `repo.calls == []`: a permission check
that fires *after* the queue row exists is decoration.
"""

import pathlib

import pytest

from crawler.application import launch_investigation_use_case as li
from crawler.application.launch_investigation_use_case import LaunchError
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy import fetch_window as fw
from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES
from crawler.domain.policy.frontier import ANALYST_REQUEST
from crawler.domain.policy.permissions import NotAuthorized

ADMIN = Analyst(analyst_id=1, username="admin", role=Role.ADMIN, is_active=True)
ANALYST = Analyst(analyst_id=2, username="vedant", role=Role.ANALYST, is_active=True)
GONE = Analyst(analyst_id=3, username="former", role=Role.ANALYST, is_active=False)

REPO_ROOT = pathlib.Path(__file__).parent.parent


class FakeInvestigation:
    """Records every call, so a guard test can assert nothing was reached."""

    def __init__(self, known=None, open_task=None, resolve=(77, True), ids=(None, None),
                 settled=None, adopted=True):
        self._settled = settled
        self.known = known
        self.open_task = open_task
        self.adopted = adopted
        self._resolve = resolve
        self._ids = ids
        self.calls = []
        self.next_task_id = 42

    def find_channel(self, numeric_id=None, handle=None):
        self.calls.append(("find_channel", numeric_id, handle))
        return self.known

    def open_fetch_task(self, channel_id):
        self.calls.append(("open_fetch_task", channel_id))
        return self.open_task

    def adopt_task(self, task_id, *, launch_id, requested_by):
        self.calls.append(("adopt_task", task_id, launch_id, requested_by))
        return self.adopted

    def request_refetch(self, channel_id, limit, requested_by, params=None):
        self.calls.append(("request_refetch", channel_id, limit, requested_by, params))
        return self.next_task_id

    def queue_resolve(self, target, origin, params=None):
        # The whole SeedTarget, as `SeedRepository.queue` takes it — the kind travels with the
        # identifier rather than beside it.
        self.calls.append(("queue_resolve", target.identifier, origin, target.kind, params))
        return self._resolve

    def message_id_range(self, channel_id):
        return self._ids

    def settled_as(self, identifier):
        self.calls.append(("settled_as", identifier))
        return self._settled

    def clear_settled(self, identifier):
        self.calls.append(("clear_settled", identifier))
        self._settled = None
        return 1


class FakeRegistry:
    """The global seed registry, which records that a human nominated a target."""

    def __init__(self, known=None):
        self._known = known
        self.remembered = []

    def lookup(self, target):
        return self._known

    def remember(self, target, *, actor=None, campaign=None, note=None):
        self.remembered.append({"kind": target.kind, "identifier": target.identifier,
                                "by": getattr(actor, "username", None),
                                "campaign": campaign, "note": note})
        return {"identifier": target.identifier}, True


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append({"actor": actor, "action": action, **kwargs})


KNOWN = {"channel_id": 555, "username": "rummyking", "title": "Rummy King"}


# --------------------------------------------------------------------------------- the guard
def test_an_unauthenticated_caller_reaches_no_repository():
    repo = FakeInvestigation(known=KNOWN)
    with pytest.raises(NotAuthorized):
        li.launch(None, "default", "@rummyking", investigation=repo)
    assert repo.calls == []


def test_a_deactivated_analyst_reaches_no_repository():
    """Revoking access has to take effect for somebody already holding a session."""
    repo = FakeInvestigation(known=KNOWN)
    with pytest.raises(NotAuthorized):
        li.launch(GONE, "default", "@rummyking", investigation=repo)
    assert repo.calls == []


def test_the_permission_check_comes_before_the_target_is_parsed():
    """An unauthorised caller must get 'not permitted', not a parse error implying it would
    otherwise have worked."""
    repo = FakeInvestigation()
    with pytest.raises(NotAuthorized):
        li.launch(None, "default", "!!! not a channel !!!", investigation=repo)
    assert repo.calls == []


def test_an_analyst_may_launch():
    repo = FakeInvestigation(known=KNOWN)
    result = li.launch(ANALYST, "default", "@rummyking", investigation=repo)
    assert result.kind == li.FETCH


# ------------------------------------------------------------------------- the known channel
def test_a_known_channel_goes_straight_to_a_fetch():
    repo = FakeInvestigation(known=KNOWN)
    result = li.launch(ANALYST, "default", "@rummyking", investigation=repo,
                       window=fw.build(1200))
    assert result.kind == li.FETCH
    assert result.channel_id == 555
    assert result.task_id == 42
    assert ("request_refetch", 555, 1200, "vedant", result.window.as_params()
            | {"launch": result.launch_id, "requested_by": "vedant"}) in repo.calls


def test_the_window_reaches_the_queue_row_intact():
    repo = FakeInvestigation(known=KNOWN)
    window = fw.build(900, oldest_first=True, search="upi")
    li.launch(ANALYST, "default", "@rummyking", investigation=repo, window=window)
    params = next(c for c in repo.calls if c[0] == "request_refetch")[4]
    assert params["oldest_first"] is True
    assert params["search"] == "upi"
    assert params["limit"] == 900


def test_a_fetch_already_in_flight_is_followed_rather_than_duplicated():
    """Pressing and seeing nothing is what makes an analyst press a third time."""
    repo = FakeInvestigation(known=KNOWN, open_task={"task_id": 9, "status": "CLAIMED"})
    result = li.launch(ANALYST, "default", "@rummyking", investigation=repo)
    assert result.created is False
    assert result.task_id == 9
    assert not [c for c in repo.calls if c[0] == "request_refetch"]


# ----------------------------------------------------------------------- the unknown channel
def test_an_unknown_handle_is_resolved_first():
    repo = FakeInvestigation(known=None, resolve=(77, True))
    result = li.launch(ANALYST, "default", "@brandnew", investigation=repo)
    assert result.kind == li.RESOLVE
    assert result.task_id == 77
    assert result.is_new_target


def test_the_resolve_is_queued_at_the_top_tier():
    """Somebody is on the page waiting. Origin is the first ORDER BY term in the claim."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "@brandnew", investigation=repo)
    call = next(c for c in repo.calls if c[0] == "queue_resolve")
    assert call[2] == ANALYST_REQUEST


def test_the_fetch_instructions_ride_on_the_resolve():
    """The analyst described the *fetch*. Dropping that at the resolve is how a carefully
    specified request becomes a default one with nothing to show that it changed."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "@brandnew", investigation=repo,
              window=fw.build(3000, oldest_first=True))
    params = next(c for c in repo.calls if c[0] == "queue_resolve")[4]
    assert params["limit"] == 3000
    assert params["oldest_first"] is True


def test_resolving_a_new_handle_needs_the_crawl_request_capability():
    """An analyst has it; the check is still made, on the path that actually resolves."""
    repo = FakeInvestigation(known=None)
    assert li.launch(ANALYST, "default", "@brandnew", investigation=repo).kind == li.RESOLVE


def test_an_already_queued_handle_still_returns_a_task_to_watch():
    repo = FakeInvestigation(known=None, resolve=(77, False))
    result = li.launch(ANALYST, "default", "@brandnew", investigation=repo)
    assert result.task_id == 77
    assert result.created is False
    assert "already queued" in result.message


def test_an_identifier_that_already_resolves_says_where_to_find_it():
    """Reached when nothing is skip-listed and nothing is open, which means the handle already
    names a channel on file. The old message guessed between that and "not a channel", which
    are entirely different things to tell somebody."""
    repo = FakeInvestigation(known=None, resolve=(None, False))
    with pytest.raises(LaunchError) as exc:
        li.launch(ANALYST, "default", "@somebody", investigation=repo)
    assert "already resolves to a channel" in str(exc.value)


# ====================================== an analyst's request overrules the crawl's skip-list
SKIPPED = {"identifier": "iulh62a9wfjknzjl", "kind": "dead",
           "first_seen": __import__("datetime").datetime(2026, 8, 11)}


def test_a_skip_listed_target_is_queued_anyway():
    """No confirmation and no second press. A person typed this target, which is the strongest
    signal the system gets. The skip-list exists to stop the *scheduler* re-checking the same
    hash every tick; one deliberate request is not that loop."""
    repo = FakeInvestigation(known=None, settled=dict(SKIPPED))
    result = li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl",
                       investigation=repo)
    assert result.kind == li.RESOLVE
    assert ("clear_settled", "IuLh62A9WFJkNzJl") in repo.calls
    assert [c for c in repo.calls if c[0] == "queue_resolve"]


def test_the_previous_conclusion_is_reported_not_hidden():
    """The work happens either way, but "this resolved to a bot in July" is worth knowing
    before waiting for the same answer."""
    repo = FakeInvestigation(known=None, settled=dict(SKIPPED))
    result = li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl",
                       investigation=repo)
    assert "written this target off" in result.message
    assert "11 Aug 2026" in result.message


def test_a_firm_previous_answer_warns_that_it_will_probably_repeat():
    repo = FakeInvestigation(known=None, settled={"identifier": "somebot", "kind": "bot",
                                                  "first_seen": None})
    result = li.launch(ANALYST, "default", "@somebotchannel", investigation=repo)
    assert "same thing again" in result.message


def test_clearing_the_skip_list_is_audited_with_what_it_was():
    """It reverses a decision the crawl made, so it has to be attributable."""
    audit = FakeAudit()
    li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl",
              investigation=FakeInvestigation(known=None, settled=dict(SKIPPED)), audit=audit)
    entry = next(e for e in audit.entries
                 if e["detail"].get("operation") == "clear_skip_list")
    assert entry["detail"]["previous_kind"] == "dead"
    assert entry["detail"]["skip_listed_at"].startswith("2026-08-11")


def test_an_unlisted_target_needs_no_clearing():
    repo = FakeInvestigation(known=None, settled=None)
    result = li.launch(ANALYST, "default", "@brandnew", investigation=repo)
    assert not [c for c in repo.calls if c[0] == "clear_settled"]
    assert "written this target off" not in result.message


# ------------------------------------------------------------------------------- the target
def test_a_numeric_id_that_is_known_needs_no_resolve():
    repo = FakeInvestigation(known=KNOWN)
    result = li.launch(ANALYST, "default", "555", investigation=repo)
    assert result.kind == li.FETCH
    assert ("find_channel", 555, None) in repo.calls


def test_an_unknown_numeric_id_is_refused_with_the_reason():
    """`get_entity` on a bare id needs an access_hash this account was never issued, and the
    failure reads as 'the channel is gone'. Queueing work that can only fail is worse."""
    repo = FakeInvestigation(known=None)
    with pytest.raises(LaunchError) as exc:
        li.launch(ANALYST, "default", "2138301371", investigation=repo)
    assert "access key per account" in str(exc.value)
    assert not [c for c in repo.calls if c[0] in ("queue_resolve", "request_refetch")]


def test_an_unparseable_target_is_a_message_not_a_traceback():
    repo = FakeInvestigation()
    with pytest.raises(LaunchError):
        li.launch(ANALYST, "default", "!!", investigation=repo)


def test_an_empty_target_is_refused():
    with pytest.raises(LaunchError):
        li.launch(ANALYST, "default", "   ", investigation=FakeInvestigation())


# ------------------------------------------------------------------------------ the account
def test_naming_an_account_pins_the_task_to_it():
    repo = FakeInvestigation(known=KNOWN)
    li.launch(ANALYST, "default", "@rummyking", investigation=repo,
              account={"account_id": 3, "label": "acct-3"})
    params = next(c for c in repo.calls if c[0] == "request_refetch")[4]
    assert params["account_id"] == "3"
    assert params["account_label"] == "acct-3"


def test_the_pinned_id_is_stored_as_text_because_jsonb_compares_as_text():
    """`->>` always yields text. An int here would give "3" on one side and 3 on the other,
    producing a task no account could ever claim while everything about it looked correct."""
    repo = FakeInvestigation(known=KNOWN)
    li.launch(ANALYST, "default", "@rummyking", investigation=repo,
              account={"account_id": 3, "label": "acct-3"})
    params = next(c for c in repo.calls if c[0] == "request_refetch")[4]
    assert isinstance(params["account_id"], str)


def test_no_account_means_the_pool_and_stores_no_pin():
    repo = FakeInvestigation(known=KNOWN)
    li.launch(ANALYST, "default", "@rummyking", investigation=repo, account=None)
    params = next(c for c in repo.calls if c[0] == "request_refetch")[4]
    assert "account_id" not in params


# -------------------------------------------------------------------------------- the audit
def test_the_audit_records_the_window_and_who_ran_it():
    audit = FakeAudit()
    repo = FakeInvestigation(known=KNOWN)
    li.launch(ANALYST, "default", "@rummyking", investigation=repo, audit=audit,
              window=fw.build(1200, search="upi"),
              account={"account_id": 3, "label": "acct-3"})
    entry = audit.entries[-1]
    assert entry["detail"]["window"]["search"] == "upi"
    assert entry["detail"]["account"] == "acct-3"
    assert entry["detail"]["narrowed"] is True
    assert entry["detail"]["rescored"] is False


def test_the_audit_carries_both_the_parameters_and_the_sentence_the_analyst_read():
    """They agree here and would not if a control were ever mislabelled. Reviewing a disputed
    export needs both halves."""
    audit = FakeAudit()
    li.launch(ANALYST, "default", "@rummyking",
              investigation=FakeInvestigation(known=KNOWN), audit=audit,
              window=fw.build(1200))
    detail = audit.entries[-1]["detail"]
    assert detail["window"] == {"limit": 1200}
    assert "1,200 messages" in detail["window_text"]


def test_a_refusal_to_duplicate_is_audited_too():
    audit = FakeAudit()
    repo = FakeInvestigation(known=KNOWN, open_task={"task_id": 9, "status": "PENDING"})
    li.launch(ANALYST, "default", "@rummyking", investigation=repo, audit=audit)
    assert audit.entries[-1]["outcome"] == "already_queued"


def test_no_session_file_or_credential_reaches_the_audit():
    """Never put a credential in an audit entry. A session name is the file a login token
    lives in."""
    audit = FakeAudit()
    li.launch(ANALYST, "default", "@rummyking",
              investigation=FakeInvestigation(known=KNOWN), audit=audit,
              account={"account_id": 3, "label": "acct-3"})
    text = repr(audit.entries[-1])
    assert ".session" not in text
    assert "api_hash" not in text


def test_a_launch_works_without_an_audit_log():
    """The log is a courtesy; a missing one must not refuse legitimate work."""
    assert li.launch(ADMIN, "default", "@rummyking",
                     investigation=FakeInvestigation(known=KNOWN)).task_id == 42


# --------------------------------------------------------------------------------- defaults
def test_omitting_the_window_still_produces_a_bounded_one():
    repo = FakeInvestigation(known=KNOWN)
    result = li.launch(ANALYST, "default", "@rummyking", investigation=repo)
    assert result.window.limit > 0
    assert result.window.is_representative


def test_a_requested_depth_is_clamped_before_it_reaches_the_queue():
    """A row claiming 9,000 when 3,000 will be read is a record of something that did not
    happen."""
    repo = FakeInvestigation(known=KNOWN)
    result = li.launch(ANALYST, "default", "@rummyking", investigation=repo,
                       requested_depth=99_000)
    assert result.window.limit == MAX_REFETCH_MESSAGES
    assert next(c for c in repo.calls if c[0] == "request_refetch")[2] == MAX_REFETCH_MESSAGES


def test_every_launch_carries_an_id_the_page_can_follow_the_chain_by():
    repo = FakeInvestigation(known=None)
    result = li.launch(ANALYST, "default", "@brandnew", investigation=repo)
    params = next(c for c in repo.calls if c[0] == "queue_resolve")[4]
    assert params["launch"] == result.launch_id
    assert result.launch_id


# ================================================ the kind of target must reach the observation
def test_an_invite_is_recorded_as_an_invite():
    """The bug that killed a real request on 2026-08-11. `worker.resolve_is_invite` asks
    `observations` what a target is and only guesses from the string when nothing recorded it.
    The guess is `_USERNAME_RE`, which a great many invite hashes satisfy — `IuLh62A9WFJkNzJl`
    is sixteen alphanumerics starting with a letter, so it reads as an ordinary username. A
    resolve queued without the kind sends an invite to `get_entity` as a handle, and it fails
    with "no such username", which reads as the channel not existing."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl", investigation=repo)
    call = next(c for c in repo.calls if c[0] == "queue_resolve")
    assert call[1] == "IuLh62A9WFJkNzJl"
    assert call[3] == "PRIVATE_INVITE"


def test_a_handle_is_recorded_as_a_public_username():
    """The other half. Sending a mixed-case username down the invite path would spend the most
    ban-prone call the crawler makes on something that never needed it."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "@BrandNewChannel", investigation=repo)
    assert next(c for c in repo.calls if c[0] == "queue_resolve")[3] == "PUBLIC_USERNAME"


def test_an_invite_hash_keeps_its_case():
    """Invite hashes are opaque and case-sensitive. Folding one produces a hash that opens
    nothing."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl", investigation=repo)
    assert next(c for c in repo.calls if c[0] == "queue_resolve")[1] == "IuLh62A9WFJkNzJl"


# ================================================ one path for a human-chosen target
def _code_of(path, function):
    """The executable body of a function, with its docstring removed.

    Reading the raw source would match the *prose*: both of these functions explain, at
    length, the very call they must not make, so a naive `in` check passes on the comment
    and proves nothing. This project has been caught by that twice already.
    """
    import ast
    tree = ast.parse(pathlib.Path(path).read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            body = node.body[1:] if ast.get_docstring(node) else node.body
            return "\n".join(ast.unparse(n) for n in body)
    raise AssertionError(f"{function} not found in {path}")


def test_a_launch_and_a_seed_enter_the_queue_through_the_same_function():
    """The structural fix for the invite bug.

    `InvestigationRepository.queue_resolve` briefly had its own copy of "record the kind, then
    queue the resolve", and the copy was one line short: it omitted `upsert_observation`. That
    line is the whole difference between an invite hash going to `CheckChatInvite` and going to
    `get_entity` as a username, and a real request died on it. Two copies of the rule is the
    defect; one function is the fix, and this asserts there is still only one.
    """
    code = _code_of(REPO_ROOT / "crawler/adapters/persistence/postgres/investigation_repository.py",
                    "queue_resolve")
    assert "SeedRepository(self._conn).queue(" in code, \
        "queue_resolve must delegate to SeedRepository.queue, not re-implement it"
    assert "create_resolve_task_if_new" not in code, \
        "queue_resolve must not call create_resolve_task_if_new directly -- that is the " \
        "shortcut that skipped upsert_observation and sent an invite down the username path"


def test_complaint_intake_enters_the_queue_through_the_same_function():
    """The third caller, held to the rule the first two are.

    A complaint names channels a person chose, so it is the same kind of target as a seed and
    a launch and must take the same path. Written as an assertion rather than trusted to the
    convention, because the convention is exactly what failed last time: the launch panel's
    copy looked right, was one line short, and sent a live invite hash to `get_entity` as a
    username.
    """
    code = _code_of(REPO_ROOT / "crawler/application/complaint_intake_use_case.py", "_accept")
    assert "seeds.queue(" in code, \
        "complaint intake must queue through SeedRepository.queue"
    for shortcut in ("create_resolve_task_if_new", "upsert_observation", "create_task"):
        assert shortcut not in code, (
            f"complaint intake calls {shortcut} directly; that is the shortcut that skipped "
            "the observation and sent an invite down the username path")


def test_the_seed_repository_records_the_kind_before_queueing():
    """The line the copy was missing, asserted where it lives."""
    code = _code_of(REPO_ROOT / "crawler/adapters/persistence/postgres/seed_repository.py", "queue")
    assert code.index("ObservationRepository") < code.index("create_resolve_task_if_new"), \
        "the observation must be recorded before the task is queued"


# =========================== a launched target is a human-nominated target, and is recorded
def test_a_launched_target_is_recorded_in_the_seed_registry():
    """The queue answers "is this being worked on". `crawl.seeds` answers "who asked for this,
    when, and what became of it" — and it survives the run *and the channel being banned*,
    which is exactly when reconstructing the history from live data fails. Before this, a
    channel an analyst had investigated looked, in the registry, like one nobody had named."""
    registry = FakeRegistry()
    li.launch(ANALYST, "default", "@brandnew",
              investigation=FakeInvestigation(known=None), registry=registry)
    assert registry.remembered == [{"kind": "PUBLIC_USERNAME", "identifier": "brandnew",
                                    "by": "vedant", "campaign": "default",
                                    "note": "Nominated from the Investigation page"}]


def test_an_invite_is_registered_under_its_own_kind():
    registry = FakeRegistry()
    li.launch(ANALYST, "default", "https://t.me/+IuLh62A9WFJkNzJl",
              investigation=FakeInvestigation(known=None), registry=registry)
    assert registry.remembered[0]["kind"] == "PRIVATE_INVITE"


def test_registering_does_not_change_the_queue_tier():
    """A seed is queued at ADMIN_SEED and steers the crawl. A launch stays at
    ANALYST_REQUEST, which is higher and means something different — somebody is waiting on a
    page. Recording provenance and choosing a priority are separate decisions, and conflating
    them would turn a one-off question into a permanent crawl root."""
    repo = FakeInvestigation(known=None)
    li.launch(ANALYST, "default", "@brandnew", investigation=repo, registry=FakeRegistry())
    assert next(c for c in repo.calls if c[0] == "queue_resolve")[2] == ANALYST_REQUEST


def test_a_previous_nomination_is_reported_back():
    """Two analysts independently naming the same channel is the cheapest corroboration this
    system has, and it was thrown away every time somebody re-typed a handle."""
    import datetime
    registry = FakeRegistry(known={"first_added_by": "asha", "times_submitted": 3,
                                   "first_added_at": datetime.datetime(2026, 8, 6)})
    result = li.launch(ANALYST, "default", "@brandnew",
                       investigation=FakeInvestigation(known=None), registry=registry)
    assert "asha nominated this target" in result.message
    assert "06 Aug 2026" in result.message
    assert "3 submissions before yours" in result.message


def test_a_first_nomination_says_nothing_extra():
    result = li.launch(ANALYST, "default", "@brandnew",
                       investigation=FakeInvestigation(known=None), registry=FakeRegistry())
    assert "nominated this target" not in result.message


def test_a_refetch_of_a_known_channel_is_not_registered():
    """The registry is about nominating a target for identification. Registering every
    re-fetch would fill it with rows that answer nothing."""
    registry = FakeRegistry()
    li.launch(ANALYST, "default", "@rummyking",
              investigation=FakeInvestigation(known=KNOWN), registry=registry)
    assert registry.remembered == []


def test_a_launch_still_works_with_no_registry():
    """The registry is provenance, not permission. A missing one must not refuse the work."""
    result = li.launch(ANALYST, "default", "@brandnew",
                       investigation=FakeInvestigation(known=None), registry=None)
    assert result.kind == li.RESOLVE


# ------------------------------------- attaching to a fetch the crawl already started
# A launch that lands on an open fetch does not duplicate it — it hands back that task's id.
# When the open task is the crawl's own it carries no `requested_by` and no `launch`, and both
# panels that exist to follow a job filter on exactly those: the queue on `requested_by`, the
# progress panel on the `launch` id. So the analyst was pointed at a row that then appeared
# nowhere, which reads as their request having vanished. 4,476 crawl-created fetches carry NULL
# params, so this is the ordinary case whenever the crawl reaches a channel first.
#
# Seen on `LOTUS365 ORIGINAL` (2365144611): three launches by danush12, then the crawl queued
# its own fetch at origin 10, and the fourth launch attached to that one and disappeared.
def test_attaching_to_an_existing_fetch_records_who_is_now_waiting():
    repo = FakeInvestigation(known=KNOWN, open_task={"task_id": 15872})
    result = li.launch(ANALYST, "default", "@lotusbook_99exch_swamiji",
                              investigation=repo)
    assert result.created is False
    assert result.task_id == 15872
    adopt = [c for c in repo.calls if c[0] == "adopt_task"]
    assert adopt, "the task handed back was not adopted, so no panel can show it"
    _, task_id, launch_id, who = adopt[0]
    assert task_id == 15872
    assert launch_id == result.launch_id      # the progress panel follows this
    assert who == ANALYST.username            # the queue panel filters on this


def test_attaching_does_not_queue_a_duplicate_fetch():
    """Adoption is a record of who is waiting, not a second request."""
    repo = FakeInvestigation(known=KNOWN, open_task={"task_id": 15872})
    li.launch(ANALYST, "default", "@lotusbook_99exch_swamiji",
                              investigation=repo)
    assert not [c for c in repo.calls if c[0] == "request_refetch"]


def test_a_task_that_finished_while_attaching_says_so():
    """`adopt_task` updates only a PENDING or CLAIMED row. Losing the race means the fetch
    completed, and reporting "following that one" would leave somebody waiting on nothing."""
    repo = FakeInvestigation(known=KNOWN, open_task={"task_id": 15872}, adopted=False)
    result = li.launch(ANALYST, "default", "@lotusbook_99exch_swamiji",
                              investigation=repo)
    assert "finished just now" in result.message


def test_a_fresh_launch_still_carries_its_own_provenance():
    """The ordinary path is untouched: no open task, so a new row is queued with the window."""
    repo = FakeInvestigation(known=KNOWN, open_task=None)
    result = li.launch(ANALYST, "default", "@lotusbook_99exch_swamiji",
                              investigation=repo)
    assert result.created is True
    assert not [c for c in repo.calls if c[0] == "adopt_task"]
    (_, _, _, _, params), = [c for c in repo.calls if c[0] == "request_refetch"]
    assert params["requested_by"] == ANALYST.username
    assert params["launch"] == result.launch_id


# ============================== a target the crawl has seen but never read is still queued
class _Tasks:
    """A CrawlTaskRepository that refuses the resolve, the way a known channel makes it."""

    def __init__(self, *, channel_id=None, crawled=False, open_fetch=None, readable=True):
        self._channel_id, self._crawled, self._open = channel_id, crawled, open_fetch
        self._readable = readable
        self.created = []

    def readable_by_any_account(self, channel_id):
        return self._readable

    def create_resolve_task_if_new(self, identifier, priority=None, origin=None, params=None):
        return False                      # already resolves to a known channel

    def channel_already_known(self, identifier):
        return self._channel_id

    def never_crawled(self, channel_id):
        return not self._crawled

    def open_fetch_task(self, channel_id):
        return self._open

    def create_task(self, channel_id, task_type, **kw):
        self.created.append((channel_id, task_type, kw.get("origin"),
                             kw.get("target_identifier")))


class _Observations:
    def __init__(self):
        self.recorded = []
        self.non_channels = []

    def record(self, kind, identifier):
        self.recorded.append((kind, identifier))

    def mark_non_channel(self, identifier, kind="user"):
        self.non_channels.append((identifier, kind))


def _queue_with(monkeypatch, tasks, identifier="murliwalabook", observations=None):
    from crawler.adapters.persistence.postgres import seed_repository as module
    from crawler.domain.extraction import seeds as seed_kinds

    monkeypatch.setattr(module, "CrawlTaskRepository", lambda conn: tasks)
    monkeypatch.setattr(module, "ObservationRepository",
                        lambda conn: observations or _Observations())
    target = seed_kinds.SeedTarget("PUBLIC_USERNAME", identifier)
    return module.SeedRepository(object()).queue(target, origin=30)


def test_a_bot_is_settled_as_a_non_channel_rather_than_left_waiting(monkeypatch):
    """Telegram enforces the `bot` suffix, so this is decided without asking anybody.

    `create_resolve_task_if_new` already refused these, but said so by returning False and
    recording nothing — so no channel, no task and no skip-list row existed, and
    `complaints.state_for` reads that combination as `queued`. Complaints 182, 195 and 209
    each named one bot and sat in `waiting` for ever. The conclusion goes in the skip-list,
    which `_SETTLED` already maps to `not_a_channel`.
    """
    observations, tasks = _Observations(), _Tasks()
    assert _queue_with(monkeypatch, tasks, "amit_dmbot", observations) is False
    assert observations.non_channels == [("amit_dmbot", "bot")]
    assert tasks.created == []                # and no API budget is spent finding out


def test_a_bot_is_still_recorded_as_an_observation(monkeypatch):
    """The reference was really seen. Refusing to crawl it is not a reason to forget it."""
    observations = _Observations()
    _queue_with(monkeypatch, _Tasks(), "amit_dmbot", observations)
    assert observations.recorded == [("PUBLIC_USERNAME", "amit_dmbot")]


def test_a_known_but_never_crawled_channel_gets_its_fetch_queued(monkeypatch):
    """The bug, seen live on complaint 94.

    `create_resolve_task_if_new` skips an identifier that already resolves to a known channel
    — correctly, since re-resolving spends the budget that caps the crawl. But only a resolve
    creates the FETCH_HISTORY behind it, so the target had no resolve *and* no fetch, and sat
    in `crawling` for ever with nothing working on it.
    """
    tasks = _Tasks(channel_id=1882674820, crawled=False, readable=True)
    assert _queue_with(monkeypatch, tasks) is True
    assert tasks.created == [(1882674820, "FETCH_HISTORY", 30, None)]


def test_a_channel_no_account_can_read_gets_a_resolve_not_a_fetch(monkeypatch):
    """The second half, and the one that bites silently.

    A channel discovered from a forward header is known by id and title with no
    `channel_access` row — an `access_hash` is per account and nobody has resolved it.
    `claim_next_task` requires READABLE or MEMBER for a FETCH_HISTORY, so a fetch queued for
    one waits PENDING for ever with no assignment, no error and no reason. A resolve is
    claimable on the budget alone and creates the fetch itself once it has a hash.
    """
    tasks = _Tasks(channel_id=1882674820, crawled=False, readable=False)
    assert _queue_with(monkeypatch, tasks) is True
    assert tasks.created == [(None, "RESOLVE_ENTITY", 30, "murliwalabook")]


def test_a_channel_already_read_is_not_read_again(monkeypatch):
    """`never_crawled` is the guard. Re-reading spends an account on a channel already on file."""
    tasks = _Tasks(channel_id=1882674820, crawled=True)
    assert _queue_with(monkeypatch, tasks) is False
    assert tasks.created == []


def test_pressing_it_twice_does_not_queue_two_fetches(monkeypatch):
    """`open_fetch_task` is the second guard: a fetch already waiting is the same request."""
    tasks = _Tasks(channel_id=1882674820, crawled=False, open_fetch={"task_id": 1},
                   readable=True)
    assert _queue_with(monkeypatch, tasks) is False
    assert tasks.created == []


def test_an_identifier_that_resolves_to_nothing_queues_nothing(monkeypatch):
    """No channel to fetch. The resolve was refused for one of the other reasons — a bot
    username, a settled skip-list entry — and inventing a fetch would have no target."""
    tasks = _Tasks(channel_id=None)
    assert _queue_with(monkeypatch, tasks) is False
    assert tasks.created == []
