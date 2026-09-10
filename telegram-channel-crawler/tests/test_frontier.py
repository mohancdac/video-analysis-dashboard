"""The frontier: which discovered references get crawled, and in what order.

The rule that governs how the crawler spends a rate-limited API budget. Until now it lived
inside `schedule_new_targets` alongside its gathering query, so exercising it needed
Postgres and a populated run — which is why a policy this consequential had no direct tests
at all.

Several of these encode decisions that were made the hard way and reverted once. Where that
is so, the docstring says which, because "why is a bare mention deferred" is exactly the
question someone will try to answer by changing it.
"""

import dataclasses

import pytest

from crawler.domain.policy import frontier
from crawler.domain.policy.frontier import (
    BACKUP_SUCCESSOR,
    CORROBORATED_MENTION,
    DEFER,
    PRIVATE_INVITE,
    PUBLIC_LINK,
    SEED,
    Candidate,
    decide,
    expandable_classes,
    explain,
    passes_niche_gate,
    priority_for,
)


def onniche(**kw):
    """A candidate that passes the niche gate, so priority is what is under test."""
    return Candidate(identifier=kw.pop("identifier", "someguide"), from_onniche=True, **kw)


# ------------------------------------------------------------------- priority order
def test_a_backup_successor_outranks_everything():
    """A successor is named ONCE, as a bare mention. Deferring it means the trail goes cold:
    by the time a second channel cites it, the original is already banned."""
    candidate = onniche(identifier="newbackup")
    assert priority_for(candidate, {"newbackup"}) == BACKUP_SUCCESSOR


def test_a_backup_flag_beats_an_invite():
    """Checked before is_invite on purpose — a named successor must not queue behind a
    ban-prone invite check."""
    candidate = onniche(identifier="newbackup", is_invite=True)
    assert priority_for(candidate, {"newbackup"}) == BACKUP_SUCCESSOR


def test_backup_matching_is_case_insensitive():
    """The promotions table stores lowercased ref_keys; observations preserve case."""
    assert priority_for(onniche(identifier="NewBackup"), {"newbackup"}) == BACKUP_SUCCESSOR


def test_a_public_link_beats_a_private_invite():
    """A t.me link is one cheap ResolveUsername for id + access_hash and READABLE access.
    An invite needs CheckChatInvite — the most ban-prone call — and then a join."""
    assert priority_for(onniche(has_link=True)) == PUBLIC_LINK
    assert priority_for(onniche(is_invite=True)) == PRIVATE_INVITE
    assert PUBLIC_LINK > PRIVATE_INVITE


def test_an_invite_is_checked_before_the_cheap_public_paths():
    """Otherwise a corroborated invite would be scored as a corroborated mention and jump
    ahead of public handles."""
    candidate = onniche(is_invite=True, has_link=True, observers=9)
    assert priority_for(candidate) == PRIVATE_INVITE


def test_a_corroborated_mention_is_queued():
    assert priority_for(onniche(observers=2)) == CORROBORATED_MENTION
    assert priority_for(onniche(observers=17)) == CORROBORATED_MENTION


def test_a_single_bare_mention_is_deferred_not_dropped():
    """Promoting these on first sighting was tried and reverted. One High-Risk broadcast
    channel that trades Telegram handles produced 35 junk targets on its own — aaaa, bbbb,
    john, winter. A t.me *link* still promotes immediately; a bare mention usually means
    somebody tagged a person."""
    assert priority_for(onniche(observers=1)) is DEFER
    assert priority_for(onniche(observers=0)) is DEFER


def test_a_seed_is_always_promoted():
    """Operator-chosen, so a fresh crawl can bootstrap from nothing."""
    assert priority_for(Candidate("myseed", is_seed=True)) == SEED


def test_a_link_beats_a_seed_and_a_seed_beats_nothing():
    assert priority_for(onniche(has_link=True, is_seed=True)) == PUBLIC_LINK
    assert priority_for(Candidate("s", is_seed=True, observers=1)) == SEED


@pytest.mark.parametrize("observers", [None, 0, 1])
def test_a_null_or_low_observer_count_does_not_crash_or_promote(observers):
    """observers arrives from a SQL count() that can be NULL."""
    assert priority_for(onniche(observers=observers)) is DEFER


# ----------------------------------------------------------------------- niche gate
def test_a_reference_seen_only_from_off_niche_channels_is_not_crawled():
    """This is what stops the frontier drifting into the crypto graph that gambling channels
    cross-promote."""
    assert not passes_niche_gate(Candidate("cryptothing", observers=5, has_link=True))


def test_a_seed_passes_the_gate_without_an_on_niche_referrer():
    assert passes_niche_gate(Candidate("myseed", is_seed=True))


def test_an_on_niche_referrer_passes_the_gate():
    assert passes_niche_gate(Candidate("x", from_onniche=True))


def test_the_gate_is_applied_by_decide_not_left_to_the_caller():
    """It used to be a WHERE clause in the query. If decide ignored it, every off-niche
    reference in the database would suddenly be queued."""
    off_niche = Candidate("cryptothing", observers=9, has_link=True)
    assert decide([off_niche]) == []


def test_an_off_niche_reference_promotes_later_if_a_gambling_channel_cites_it():
    """Nothing is lost permanently — from_onniche flips and it promotes on a later tick."""
    ident = "someguide"
    assert decide([Candidate(ident, has_link=True)]) == []
    assert decide([Candidate(ident, has_link=True, from_onniche=True)]) == \
        [(ident, PUBLIC_LINK)]


# ---------------------------------------------------------------- expansion sources
def test_the_default_threshold_expands_from_high_and_medium_risk():
    assert expandable_classes(30) == ["High Risk (Gambling)", "Medium Risk"]


def test_a_strict_threshold_expands_only_from_high_risk():
    assert expandable_classes(60) == ["High Risk (Gambling)"]
    assert expandable_classes(100) == ["High Risk (Gambling)"]


@pytest.mark.parametrize("bad", [None, "", "abc", object()])
def test_an_unusable_threshold_falls_back_to_the_default_breadth(bad):
    """A misconfigured EXPAND_MIN_RISK must not silently narrow the crawl to nothing."""
    assert expandable_classes(bad) == ["High Risk (Gambling)", "Medium Risk"]


def test_gray_band_crypto_is_not_an_expansion_source():
    """The classifier demotes it to 'Crypto (non-gambling)' precisely so it cannot expand."""
    for classes in (expandable_classes(30), expandable_classes(60)):
        assert "Crypto (non-gambling)" not in classes
        assert "Low Risk / Clean" not in classes


# --------------------------------------------------------------------------- decide
def test_decide_returns_identifier_priority_pairs_dropping_deferrals():
    candidates = [
        onniche(identifier="linked", has_link=True),
        onniche(identifier="corroborated", observers=3),
        onniche(identifier="oneoff", observers=1),          # deferred
        onniche(identifier="invited", is_invite=True),
        Candidate("offniche", has_link=True),               # gated out
    ]
    assert decide(candidates) == [
        ("linked", PUBLIC_LINK),
        ("corroborated", CORROBORATED_MENTION),
        ("invited", PRIVATE_INVITE),
    ]


def test_decide_preserves_input_order_so_two_runs_agree():
    """A set would make repeated runs over the same data insert in different orders."""
    candidates = [onniche(identifier=f"c{i}", has_link=True) for i in range(6)]
    assert [i for i, _ in decide(candidates)] == [f"c{i}" for i in range(6)]


def test_decide_handles_an_empty_frontier():
    assert decide([]) == []
    assert decide([], {"anything"}) == []


def test_decide_accepts_a_missing_backup_set():
    assert decide([onniche(has_link=True)]) == [("someguide", PUBLIC_LINK)]


def test_the_original_identifier_case_is_preserved_in_the_decision():
    """The identifier is written to crawl_tasks and resolved against Telegram; only the
    backup-flag comparison is case-insensitive."""
    assert decide([onniche(identifier="AgnesOdds1", has_link=True)]) == \
        [("AgnesOdds1", PUBLIC_LINK)]


# -------------------------------------------------------------------------- explain
def test_every_outcome_has_an_explanation():
    cases = [
        (onniche(identifier="b"), {"b"}, "backup"),
        (onniche(is_invite=True), (), "invite"),
        (onniche(has_link=True), (), "t.me link"),
        (onniche(observers=4), (), "4 channels"),
        (Candidate("s", is_seed=True), (), "seed"),
        (onniche(observers=1), (), "corroboration"),
        (Candidate("off", has_link=True), (), "off-niche"),
    ]
    for candidate, flagged, fragment in cases:
        assert fragment in explain(candidate, flagged)


def test_explain_agrees_with_priority_for():
    """An explanation that can drift from the decision it describes is worse than none."""
    candidates = [
        onniche(identifier="b"), onniche(is_invite=True), onniche(has_link=True),
        onniche(observers=3), Candidate("s", is_seed=True), onniche(observers=1),
        Candidate("off", has_link=True),
    ]
    for candidate in candidates:
        flagged = {"b"}
        deferred = (not passes_niche_gate(candidate)
                    or priority_for(candidate, flagged) is DEFER)
        assert deferred == explain(candidate, flagged).startswith("deferred")


# ------------------------------------------------------------------------- entities
def test_a_candidate_cannot_be_edited_by_the_decision_it_feeds():
    with pytest.raises(dataclasses.FrozenInstanceError):
        onniche().has_link = True


def test_the_key_is_the_lowercased_identifier():
    assert Candidate("AgnesOdds1").key == "agnesodds1"
    assert Candidate(None).key == ""


# --------------------------------------------------------- constants are shared, not copied
def test_the_queue_reads_the_policys_constants_rather_than_keeping_its_own():
    """Two copies of GAMBLING_CLASSES would let the gathering query and the decision disagree
    about what is even crawlable.

    Asserted against the module that runs the query. Comparing the policy to itself would pass
    whatever either side held, which is what this checked after the constant moved.
    """
    from crawler.adapters.persistence.postgres import crawl_task_repository as queue

    assert queue.GAMBLING_CLASSES is frontier.GAMBLING_CLASSES


# ============================================================== origin (the interrupt tier)
def test_a_human_request_outranks_every_discovered_priority():
    """The bug this column exists to fix.

    A seed used to enter the queue at priority 0 — below PRIVATE_INVITE (1), below
    CORROBORATED_MENTION (2), below PUBLIC_LINK (3), and behind every pending fetch, which
    the claim ordering scores at 100. Origin sorts first precisely so no amount of
    crawl-discovered evidence can outrank somebody typing a channel in.
    """
    assert frontier.ADMIN_SEED > frontier.DISCOVERED
    assert frontier.ANALYST_REQUEST > frontier.ADMIN_SEED
    assert min(frontier.ORIGINS) == frontier.DISCOVERED
    # The tiers are a separate sort key from evidence, not a bigger number added to it, so a
    # lower tier cannot be climbed out of however strong its evidence. See the ORDER BY in
    # claim_next_task, where t.origin sorts before the task-type-plus-priority term.
    assert frontier.PUBLIC_LINK < frontier.DISCOVERED


def test_origin_for_reads_intent_rather_than_guessing():
    assert frontier.origin_for() == frontier.DISCOVERED
    assert frontier.origin_for(is_seed=True) == frontier.ADMIN_SEED
    assert frontier.origin_for(is_analyst_request=True) == frontier.ANALYST_REQUEST
    # An analyst asking for a channel that also happens to be a seed is still the analyst
    # waiting on a page, which is the more urgent of the two.
    assert frontier.origin_for(is_seed=True,
                               is_analyst_request=True) == frontier.ANALYST_REQUEST


def test_origin_propagates_to_follow_on_work():
    """A seed's resolve spawns a fetch. If the child reverted to DISCOVERED the seed would be
    resolved promptly and then wait behind the whole queue — fixed for about a day."""
    for origin in frontier.ORIGINS:
        assert frontier.inherits(origin) == origin


def test_an_unknown_origin_falls_back_to_the_bottom_tier():
    """Fail closed, as everywhere else here: an unrecognised value must not be treated as
    urgent. A row written before the column existed reads as DISCOVERED, which is the correct
    reading of history — nothing then recorded human intent, so nothing can claim any."""
    assert frontier.inherits(None) == frontier.DISCOVERED
    assert frontier.inherits(999) == frontier.DISCOVERED


# ================================================================== the halo around a lead
def test_a_leads_priority_reaches_past_the_seed_itself():
    """Before this, a seed was crawled and its neighbours reset to DISCOVERED — so the
    crawler followed one channel and then went back to a queue thousands deep. An
    investigation works outward from the lead, not one step and then away."""
    first_hop = frontier.inherited_origin(frontier.ADMIN_SEED)
    assert first_hop > frontier.DISCOVERED
    assert first_hop < frontier.ADMIN_SEED


def test_the_halo_decays_to_ordinary_crawling():
    """Bounded on purpose. Full inheritance would make everything ADMIN_SEED within a few
    hops — a seed's reachable network here is effectively the whole connected component —
    and the tier would stop distinguishing anything."""
    origin, hops = frontier.ADMIN_SEED, 0
    while origin > frontier.DISCOVERED and hops < 50:
        origin = frontier.inherited_origin(origin)
        hops += 1
    assert origin == frontier.DISCOVERED
    assert hops <= 5, "a seed's halo should not outlast the operator's own estate"


def test_a_fresh_seed_outranks_an_older_seeds_expansion():
    """A new human lead beats the automatic fan-out of an earlier one, while that fan-out
    still beats general discovery."""
    expansion = frontier.inherited_origin(frontier.ADMIN_SEED)
    assert frontier.ADMIN_SEED > expansion > frontier.DISCOVERED


def test_discovered_work_stays_at_the_bottom():
    assert frontier.inherited_origin(frontier.DISCOVERED) == frontier.DISCOVERED
    # A channel crawled before crawl_origin existed has no recorded provenance, and cannot
    # be allowed to claim any.
    assert frontier.inherited_origin(None) == frontier.DISCOVERED


# =========================================================== abandoned claims (claims.py)
def test_a_dead_workers_claim_is_released_eventually():
    """Six tasks were stuck CLAIMED, the oldest for eight days, with no worker running. The
    quiet cost is not the wrong banner: `open_fetch_task` refuses to queue a channel that
    already has an open task, so a stuck claim blocks its own replacement and the channel
    becomes permanently unfetchable."""
    from datetime import datetime, timedelta

    from crawler.domain.policy import claims

    now = datetime(2026, 8, 4, 12, 0, 0)
    assert claims.is_abandoned(now - timedelta(days=8), now)
    assert not claims.is_abandoned(now - timedelta(minutes=5), now)


def test_the_lease_is_generous_enough_for_a_flood_wait():
    """Requeueing live work would put two accounts on one channel, spending the budget that is
    the system's binding constraint twice. Waiting hours to recover costs nothing."""
    from datetime import datetime, timedelta

    from crawler.domain.policy import claims

    now = datetime(2026, 8, 4, 12, 0, 0)
    assert not claims.is_abandoned(now - timedelta(hours=3), now)
    assert claims.LEASE_SECONDS >= 4 * 60 * 60


def test_a_claim_with_no_start_time_is_abandoned():
    """Fail toward recovering the work: leaving it strands a channel permanently, releasing it
    costs at worst one duplicated fetch."""
    from datetime import datetime

    from crawler.domain.policy import claims

    assert claims.is_abandoned(None, datetime(2026, 8, 4))


def test_only_a_running_worker_means_a_crawl_is_running():
    """The banner combined these with `or`, so one stale claim reported an active crawl for
    eight days."""
    from crawler.domain.policy import claims

    assert claims.crawl_is_running(True, 0)
    assert not claims.crawl_is_running(False, 6)
