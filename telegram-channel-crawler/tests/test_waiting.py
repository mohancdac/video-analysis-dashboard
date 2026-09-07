"""Why a task is not moving. Plain function calls — no database, no framework.

Extracted from `launcher.py` so the API can give the same answer. The extraction was verified
by a differential over 11,520 (task, roster) pairs, 2,215 of which produce a reason: zero
mismatches against the original. These pin the cases that differential covered.
"""

from datetime import datetime, timedelta, timezone

import pytest

from crawler.domain.policy import clock, waiting

ACCOUNT = {"account_id": 1, "name": "acct1", "resolve_cap": 50, "invite_cap": 5,
           "resolves_used": 0, "invites_used": 0}


def task(**overrides):
    row = {"task_id": 1, "status": "PENDING", "task_type": "RESOLVE_ENTITY", "params": {}}
    row.update(overrides)
    return row


def account(**overrides):
    return {**ACCOUNT, **overrides}


# ------------------------------------------------------------------ nothing to explain
@pytest.mark.parametrize("status", ["CLAIMED", "DONE", "FAILED", "BLOCKED"])
def test_only_a_pending_task_is_waiting(status):
    """Once something has claimed it, the stage says more than any inference here could."""
    assert not waiting.reason_for(task(status=status), [account()])


def test_an_ordinary_queued_task_gives_no_reason():
    """A task sitting behind three thousand others is queued, which is ordinary, not stuck."""
    result = waiting.reason_for(task(), [account()])
    assert result.reason is None and result.message == ""
    assert not result, "Wait is falsy when there is nothing to explain"


# ---------------------------------------------------------------------------- the pin
def test_a_pin_to_an_account_that_is_not_in_the_roster():
    result = waiting.reason_for(task(params={"account_id": 99}), [account()])
    assert result.reason == waiting.NOT_IN_ROSTER
    assert "nothing can claim it" in result.message


def test_a_pin_alone_is_reported_even_when_nothing_else_is_wrong():
    """It is why no other crawler may take it, which is worth knowing on its own."""
    result = waiting.reason_for(task(params={"account_id": 1, "account_label": "acct1"}),
                                [account()])
    assert result.reason == waiting.PINNED
    assert "no other crawler may take it" in result.message


def test_a_fetch_pinned_to_an_account_with_no_read_access():
    """The stall that took a real request out of the queue entirely.

    An `access_hash` is issued per account, so `claim_next_task` only offers a FETCH_HISTORY to
    an account holding access -- and the pin stops the one that *does* hold it from taking the
    job. Nothing claims it, ever, and the row says PENDING.
    """
    result = waiting.reason_for(
        task(task_type="FETCH_HISTORY", params={"account_id": 2, "account_label": "acct2"}),
        [account(account_id=2, name="acct2")], readers=[1])
    assert result.reason == waiting.NO_READ_ACCESS
    assert "no read access" in result.message


def test_read_access_that_was_never_looked_up_is_not_reported_as_missing():
    """`readers=None` means nobody asked, which is not the same as nobody has access."""
    result = waiting.reason_for(
        task(task_type="FETCH_HISTORY", params={"account_id": 2, "account_label": "acct2"}),
        [account(account_id=2, name="acct2")], readers=None)
    assert result.reason == waiting.PINNED


# -------------------------------------------------------------------------- the budgets
def test_every_eligible_account_at_its_resolve_cap():
    result = waiting.reason_for(task(), [account(resolves_used=50)])
    assert result.reason == waiting.RESOLVE_BUDGET
    assert "50/50" in result.message
    assert "not a fault" in result.message, "the anti-ban budget doing its job is not an error"


def test_an_invite_is_held_by_the_stricter_budget_even_when_resolves_look_free():
    """`INVITE_CHECKS_PER_HOUR` is 5 against a 50/hour resolve cap, so an account reported as
    5/50 looks completely free and still cannot take this."""
    result = waiting.reason_for(task(), [account(resolves_used=5, invites_used=5)],
                                is_invite=True)
    assert result.reason == waiting.INVITE_BUDGET
    assert "private invite" in result.message and "5/5" in result.message


def test_the_resolve_budget_answers_first_so_one_cause_is_named_not_two():
    """Reported only when the resolve budget itself is not already the answer."""
    result = waiting.reason_for(task(), [account(resolves_used=50, invites_used=5)],
                                is_invite=True)
    assert result.reason == waiting.RESOLVE_BUDGET
    assert "private invite" not in result.message


def test_one_free_account_is_enough():
    result = waiting.reason_for(
        task(), [account(resolves_used=50), account(account_id=2, name="acct2")])
    assert result.reason is None


# ---------------------------------------------------------------------------- the caps
def test_the_invite_cap_can_never_exceed_its_parent():
    """Above its parent it is a cap that never binds, which reads as protection that is not
    there."""
    assert waiting.invite_cap(5, 50) == 5
    assert waiting.invite_cap(80, 50) == 50, "clamped to the resolve budget it sits inside"


def test_an_account_with_no_resolve_cap_keeps_the_configured_invite_cap():
    """No cap means unmetered, not zero — clamping to it would stop the account entirely."""
    assert waiting.invite_cap(5, 0) == 5


@pytest.mark.parametrize("cap,used,expected", [(0, 999, True), (5, 4, True), (5, 5, False)])
def test_room_is_measured_against_the_cap_and_no_cap_means_unmetered(cap, used, expected):
    assert waiting.has_invite_room({"invite_cap": cap, "invites_used": used}) is expected
    assert waiting.has_resolve_room({"resolve_cap": cap, "resolves_used": used}) is expected


# ------------------------------------------------------- nobody can read it at all
def test_a_channel_no_account_can_read_says_so_rather_than_naming_a_replacement():
    """"Move it to an account that can read this" is unactionable when there is no such
    account, which is exactly the state a private channel nobody has joined produces."""
    result = waiting.reason_for(task(task_type="FETCH_HISTORY", channel_id=7), [account()],
                                readers=[])
    assert result.reason == waiting.NO_READER
    assert "no crawler can read this channel yet" in result.message
    assert "Move it to" not in result.message


def test_it_names_the_account_that_is_one_join_away():
    """An account holding JOIN_REQUIRED has been offered the channel. Naming it is the whole
    value — the alternative left somebody staring at an empty control."""
    result = waiting.reason_for(
        task(task_type="FETCH_HISTORY", channel_id=7), [account()], readers=[],
        join_candidates=[{"account_id": 4, "name": "acct4"}])
    assert result.reason == waiting.NO_READER
    assert "acct4" in result.message and "queue the join" in result.message


def test_no_reader_outranks_the_pinned_message():
    """Both are true; only one of them can be acted on."""
    result = waiting.reason_for(
        task(task_type="FETCH_HISTORY", channel_id=7, params={"account_id": 1}),
        [account()], readers=[])
    assert result.reason == waiting.NO_READER
    assert "pinned" in result.message, "the pin still qualifies it, it just is not the cause"


def test_a_resolve_is_never_blocked_on_read_access():
    """Asking Telegram who a handle belongs to is what *produces* the access."""
    assert waiting.reason_for(task(task_type="RESOLVE_ENTITY"), [account()],
                              readers=[]).reason is None


def test_a_join_is_the_remedy_not_the_symptom():
    """A JOIN_CHANNEL needs JOIN_REQUIRED, not read access. Reporting it as unclaimable would
    explain a task the queue is not blocking."""
    assert waiting.reason_for(task(task_type="JOIN_CHANNEL", channel_id=7), [account()],
                              readers=[]).reason is None


@pytest.mark.parametrize("target,needs", [(None, True), ("@somebody", False)])
def test_a_recheck_needs_read_access_only_when_it_runs_off_a_channel_id(target, needs):
    """`claim_next_task` splits it exactly there: a bare channel id is an InputPeerChannel
    lookup needing this account's own access_hash, a username is an ordinary resolve."""
    assert waiting.needs_read_access(
        {"task_type": "RECHECK_STATUS", "target_identifier": target}) is needs


def test_readers_not_looked_up_is_not_the_same_as_nobody():
    """None means the question was not asked. Treating it as an empty set would report every
    task as unclaimable on any page that did not join the access table."""
    assert waiting.reason_for(task(task_type="FETCH_HISTORY", channel_id=7), [account()],
                              readers=None).reason is None


# --------------------------------------------------------------- a claim with nothing behind it
NOW = datetime(2026, 8, 31, 12, 0, tzinfo=timezone.utc)


def claimed(minutes_ago, **overrides):
    row = {"status": "CLAIMED", "task_type": "FETCH_HISTORY", "assigned_to": 1,
           "started_at": NOW - timedelta(minutes=minutes_ago)}
    row.update(overrides)
    return task(**row)


def orphaned(task_row, uptime):
    return waiting.orphaned_claim(task_row, worker_uptime=uptime, now=NOW,
                                  age_seconds=clock.age_seconds)


def test_a_claim_younger_than_its_worker_is_simply_running():
    assert not orphaned(claimed(5), 3600)


def test_a_claim_older_than_the_process_holding_it_cannot_be_that_process_s():
    """The case seen live: five workers up for 610 seconds holding claims 4.7 hours old, every
    one of them reported as running."""
    result = orphaned(claimed(282), 610)
    assert result.reason == waiting.ORPHANED
    assert "This is not running" in result.message
    assert "six-hour lease" in result.message, "why it matters: it blocks a replacement fetch"


def test_no_worker_at_all_is_orphaned_by_definition():
    assert orphaned(claimed(5), None).reason == waiting.ORPHANED


def test_a_claim_made_in_the_first_instants_of_a_worker_s_life_is_not_orphaned():
    """Both numbers are sampled at slightly different moments. Without the margin a healthy
    claim reads as abandoned for the first minute and a half of every worker."""
    assert not orphaned(claimed(1), 30), "60s claim against a 30s worker, inside the margin"
    assert orphaned(claimed(5), 30).reason == waiting.ORPHANED


def test_a_claim_with_no_claim_time_is_already_inconsistent():
    assert orphaned(claimed(5, started_at=None), 3600).reason == waiting.ORPHANED


@pytest.mark.parametrize("status", ["PENDING", "DONE", "FAILED"])
def test_only_a_claimed_row_can_be_orphaned(status):
    assert not orphaned(claimed(999, status=status), None)


def test_staleness_is_not_required_and_deliberately_so():
    """A worker sitting in a flood wait reports nothing for hours and is perfectly healthy.
    Conflating the two is how the first version of this rule got it wrong the other way."""
    quiet = claimed(5, progress_at=NOW - timedelta(hours=4))
    assert not orphaned(quiet, 3600), "quiet, but the worker predates the claim: it is running"


def test_the_pinned_and_the_nobody_branches_read_one_rule():
    """Found by a differential, not by reading: the pinned branch tested FETCH_HISTORY while
    its sibling tested `needs_read_access`, so a RECHECK_STATUS running off a channel id was
    unclaimable by one branch and merely "pinned" according to the other."""
    result = waiting.reason_for(
        task(task_type="RECHECK_STATUS", target_identifier=None, channel_id=7,
             params={"account_id": 1, "account_label": "acct1"}),
        [account()], readers=[2])
    assert result.reason == waiting.NO_READ_ACCESS
    assert "no read access" in result.message
