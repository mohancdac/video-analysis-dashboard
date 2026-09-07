"""Bounds on the crawl knobs.

These matter because `config.py` applies `runtime_overrides.json` with
`globals()[key] = value` at worker startup, with no validation. Before this policy existed
the only bounds were `min_value`/`max_value` on the Streamlit widgets — enforced for
somebody using the form, and not at all for a hand-edited file. An 80000-message pull typed
into that file would simply have happened, against a rate-limited API that bans accounts.
"""

import pytest

from crawler.domain.policy.crawl_limits import (
    TUNABLES,
    effective_values,
    validate_overrides,
)


# --------------------------------------------------------------------- happy path
def test_sensible_values_pass_through_unchanged():
    cleaned, problems = validate_overrides({
        "MESSAGES_PER_CHANNEL": 300,
        "RESOLVES_PER_HOUR": 10,
        "ENFORCE_NICHE_FILTER": True,
    })
    assert cleaned == {"MESSAGES_PER_CHANNEL": 300, "RESOLVES_PER_HOUR": 10,
                       "ENFORCE_NICHE_FILTER": True}
    assert problems == []


def test_numeric_strings_are_coerced():
    """A hand-edited file may quote its numbers."""
    cleaned, _ = validate_overrides({"MESSAGES_PER_CHANNEL": "300"})
    assert cleaned["MESSAGES_PER_CHANNEL"] == 300
    assert isinstance(cleaned["MESSAGES_PER_CHANNEL"], int)


@pytest.mark.parametrize("raw,expected", [
    (True, True), ("true", True), ("yes", True), ("1", True), ("on", True),
    (False, False), ("false", False), ("no", False), ("", False),
])
def test_booleans_accept_the_forms_that_show_up_in_json(raw, expected):
    cleaned, _ = validate_overrides({"ENFORCE_NICHE_FILTER": raw})
    assert cleaned["ENFORCE_NICHE_FILTER"] is expected


# ------------------------------------------------------------------------ clamping
def test_an_absurd_message_count_is_clamped_not_accepted():
    cleaned, problems = validate_overrides({"MESSAGES_PER_CHANNEL": 80000})
    assert cleaned["MESSAGES_PER_CHANNEL"] == TUNABLES["MESSAGES_PER_CHANNEL"].maximum
    assert any("clamped" in p for p in problems)


def test_a_zero_or_negative_message_count_is_raised_to_the_minimum():
    for bad in (0, -5):
        cleaned, problems = validate_overrides({"MESSAGES_PER_CHANNEL": bad})
        assert cleaned["MESSAGES_PER_CHANNEL"] == 1
        assert problems


def test_clamping_is_reported_so_the_operator_is_not_misled():
    """Silently saving a different number than was typed is worse than saying so."""
    _, problems = validate_overrides({"RESOLVES_PER_HOUR": 99999})
    assert len(problems) == 1
    assert "clamped to 500" in problems[0]


# --------------------------------------------------------------------- unknown keys
def test_an_unknown_key_is_dropped_and_reported():
    """config.py applies whatever it finds, so a typo'd key is either dead weight or an
    unintended setting. Neither should be written."""
    cleaned, problems = validate_overrides({"MESSAGES_PER_CHANNELL": 300, "DB_DSN": "x"})
    assert cleaned == {}
    assert len(problems) == 2
    assert all("not an adjustable setting" in p for p in problems)


def test_credentials_cannot_be_smuggled_in_as_overrides():
    cleaned, _ = validate_overrides({"API_ID": 1, "API_HASH": "abc", "DB_DSN": "y"})
    assert cleaned == {}


def test_a_none_value_is_dropped():
    cleaned, problems = validate_overrides({"MESSAGES_PER_CHANNEL": None})
    assert cleaned == {}
    assert problems


def test_an_unusable_type_is_dropped_not_crashed():
    cleaned, problems = validate_overrides({"MESSAGES_PER_CHANNEL": "three hundred"})
    assert cleaned == {}
    assert any("is not a int" in p for p in problems)


@pytest.mark.parametrize("empty", [None, {}])
def test_nothing_in_nothing_out(empty):
    assert validate_overrides(empty) == ({}, [])


# ------------------------------------------------------------------- cross-field
def test_an_inverted_request_delay_is_swapped():
    """random.uniform(min, max) needs min <= max or the worker's request loop raises."""
    cleaned, problems = validate_overrides({"REQUEST_DELAY_MIN": 9.0,
                                            "REQUEST_DELAY_MAX": 2.0})
    assert cleaned["REQUEST_DELAY_MIN"] == 2.0
    assert cleaned["REQUEST_DELAY_MAX"] == 9.0
    assert any("swapped" in p for p in problems)


def test_a_correctly_ordered_delay_is_left_alone():
    cleaned, problems = validate_overrides({"REQUEST_DELAY_MIN": 1.5,
                                            "REQUEST_DELAY_MAX": 4.5})
    assert (cleaned["REQUEST_DELAY_MIN"], cleaned["REQUEST_DELAY_MAX"]) == (1.5, 4.5)
    assert problems == []


def test_invite_checks_cannot_exceed_the_resolve_budget_they_sit_inside():
    """INVITE_CHECKS_PER_HOUR is a sub-budget within RESOLVES_PER_HOUR. Above it, it is a
    cap that never binds — protection that looks present and is not."""
    cleaned, problems = validate_overrides({"RESOLVES_PER_HOUR": 10,
                                            "INVITE_CHECKS_PER_HOUR": 50})
    assert cleaned["INVITE_CHECKS_PER_HOUR"] == 10
    assert any("sub-budget" in p for p in problems)


def test_invite_checks_below_the_resolve_budget_are_untouched():
    cleaned, problems = validate_overrides({"RESOLVES_PER_HOUR": 10,
                                            "INVITE_CHECKS_PER_HOUR": 5})
    assert cleaned["INVITE_CHECKS_PER_HOUR"] == 5
    assert problems == []


def test_each_cross_field_rule_works_without_its_partner_present():
    """Saving one half of a pair must not crash or invent the other."""
    assert validate_overrides({"REQUEST_DELAY_MIN": 3.0})[0] == {"REQUEST_DELAY_MIN": 3.0}
    assert validate_overrides({"INVITE_CHECKS_PER_HOUR": 5})[0] == {"INVITE_CHECKS_PER_HOUR": 5}


# ---------------------------------------------------------------------- the table
def test_every_tunable_declares_a_usable_kind():
    for key, tunable in TUNABLES.items():
        assert tunable.key == key
        assert tunable.kind in ("int", "float", "bool")
        if tunable.kind != "bool":
            assert tunable.minimum is not None and tunable.maximum is not None, \
                f"{key} is numeric but unbounded"
            assert tunable.minimum <= tunable.maximum


def test_the_table_matches_the_keys_config_actually_applies():
    """A key here that config ignores would be a setting the UI pretends to change."""
    import config
    for key in TUNABLES:
        assert key in config._TUNABLE_KEYS, f"{key} is not in config._TUNABLE_KEYS"


# --------------------------------------------------------------------- refetch depth
def test_the_refetch_ceiling_matches_the_one_the_worker_enforces():
    """A mismatch would let the UI queue a depth the worker silently clamps, so the analyst
    is told 8000 messages are coming and gets 3000."""
    import config
    from crawler.domain.policy.crawl_limits import MAX_REFETCH_MESSAGES
    assert MAX_REFETCH_MESSAGES == config.MAX_MESSAGES_PER_REQUEST


@pytest.mark.parametrize("raw,expected", [
    (500, 500), ("500", 500), (1, 1),
    (0, 1), (-10, 1),
    (99999, 3000), (3001, 3000),
])
def test_refetch_depth_is_coerced_and_clamped(raw, expected):
    from crawler.domain.policy.crawl_limits import clamp_refetch_depth
    assert clamp_refetch_depth(raw) == expected


@pytest.mark.parametrize("bad", ["lots", None, "", [1]])
def test_an_unusable_refetch_depth_is_refused(bad):
    from crawler.domain.policy.crawl_limits import clamp_refetch_depth
    with pytest.raises(ValueError, match="whole number"):
        clamp_refetch_depth(bad)


# ------------------------------------------------- what a newly started worker would use
def test_the_override_file_wins_over_what_this_process_believes():
    """The bug behind "saving does nothing".

    `config.py` applies the overrides file with `globals()[key] = value` at import, so a
    long-running process holds whatever the file said when *it* started. The Control Center
    wrote the file on save, re-read the values from the API's stale module globals, and redrew
    the form with the old numbers — so a save that had worked perfectly looked like it had
    been ignored. Measured live: the file said REQUEST_DELAY_MIN 10.0 while the API reported
    1.5.
    """
    values = effective_values(defaults={"RESOLVES_PER_HOUR": 10, "EXPAND_MIN_RISK": 30},
                              overrides={"RESOLVES_PER_HOUR": 40})
    assert values == {"RESOLVES_PER_HOUR": 40, "EXPAND_MIN_RISK": 30}


def test_a_key_the_file_does_not_carry_keeps_the_built_in_default():
    """Correct rather than incidental: for a key with no override, the process's own value IS
    the default, because nothing overwrote it."""
    assert effective_values(defaults={"RESOLVES_PER_HOUR": 10},
                            overrides={})["RESOLVES_PER_HOUR"] == 10


def test_a_file_entry_that_is_not_a_tunable_is_ignored():
    """`_TUNABLE_KEYS` in config.py decides what a worker applies. Reporting a value no worker
    would use is the same lie in the other direction."""
    values = effective_values(defaults={"RESOLVES_PER_HOUR": 10},
                              overrides={"RESOLVES_PER_HOUR": 40, "NOT_A_SETTING": 1})
    assert values == {"RESOLVES_PER_HOUR": 40}


def test_a_null_in_the_file_does_not_erase_the_default():
    """config.py skips a None the same way — `if _key in _overrides and ... is not None`."""
    assert effective_values(defaults={"RESOLVES_PER_HOUR": 10},
                            overrides={"RESOLVES_PER_HOUR": None})["RESOLVES_PER_HOUR"] == 10


def test_saving_one_setting_does_not_wipe_the_others():
    """`RuntimeOverrides.save` overwrites the file wholesale, so the use case merges.

    The Control Center happens to send every tunable each time and so never hit this. A sister
    project calling POST /api/settings/crawl with a single key would have silently reset the
    whole crawl -- and that endpoint is now documented and reachable.
    """
    from crawler.application.crawl_settings import save_crawl_tuning
    from crawler.domain.entities.analyst import Analyst, Role

    class Store:
        def __init__(self):
            self.written = {"RESOLVES_PER_HOUR": 10, "EXPAND_MIN_RISK": 30}

        def load(self):
            return dict(self.written)

        def save(self, values):
            self.written = values

    store = Store()
    save_crawl_tuning(Analyst(analyst_id=1, username="root", role=Role.ADMIN),
                      {"RESOLVES_PER_HOUR": 40}, store=store)
    assert store.written == {"RESOLVES_PER_HOUR": 40, "EXPAND_MIN_RISK": 30}
