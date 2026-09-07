"""The two backends must offer the same operations and the same shapes.

No database. The live differential — 62 operations against the real dataset, local against a
running API — is what proves the *answers* match; that is a one-off tool. This is what has to
keep holding: a method added to one backend and not the other, or a wire format that stops
round-tripping.
"""

import inspect

import pytest

from crawler.application.universal_search import Section, UniversalSearch
from crawler.domain.policy import selectors
from crawler.presentation.client import for_run
from crawler.presentation.client.base import Client
from crawler.presentation.client.http import HttpClient
from crawler.presentation.client.local import LocalClient
from crawler.presentation.client import wire

BACKENDS = (LocalClient, HttpClient)
OPERATIONS = [n for n, _ in inspect.getmembers(Client, inspect.isfunction)
              if not n.startswith("_")]


def test_there_is_more_than_one_operation_to_check():
    """Guards the two tests below from passing on an empty list."""
    assert len(OPERATIONS) >= 8


@pytest.mark.parametrize("backend", BACKENDS)
@pytest.mark.parametrize("operation", OPERATIONS)
def test_every_operation_is_implemented_on_both_backends(backend, operation):
    """A method on the interface that one backend does not answer is a page that works on
    one deployment and not the other."""
    assert getattr(backend, operation) is not getattr(Client, operation), (
        f"{backend.__name__} does not implement {operation}()")


@pytest.mark.parametrize("operation", OPERATIONS)
def test_the_signatures_match(operation):
    """Same arguments, same defaults. A default that differs is a silent behaviour change
    when a deployment switches backend."""
    local = inspect.signature(getattr(LocalClient, operation))
    http = inspect.signature(getattr(HttpClient, operation))
    assert local == http, f"{operation}: {local} vs {http}"


def test_the_selector_is_local_unless_the_environment_says_otherwise(monkeypatch):
    monkeypatch.delenv("CRAWLER_API_URL", raising=False)
    monkeypatch.delenv("CRAWLER_API_TOKEN", raising=False)
    assert isinstance(for_run("default"), LocalClient)


def test_the_selector_needs_both_a_url_and_a_token(monkeypatch):
    """A URL with no token would 401 every request; falling back is the safer failure."""
    monkeypatch.setenv("CRAWLER_API_URL", "http://x")
    monkeypatch.delenv("CRAWLER_API_TOKEN", raising=False)
    assert isinstance(for_run("default"), LocalClient)
    monkeypatch.setenv("CRAWLER_API_TOKEN", "tgc_" + "x" * 40)
    assert isinstance(for_run("default"), HttpClient)


# ------------------------------------------------------------------ the wire format
def _sample():
    return UniversalSearch(
        raw="mahadevself.com",
        sections=(Section(kind="domain", rows=({"value": "a.com", "channels": 2},),
                          total=1, corpus=33535, searched=True, note="a note"),
                  Section(kind="apk_sha256", rows=(), total=0, corpus=0, searched=False,
                          note="not searched")),
        readings=(selectors.Guess("domain", "mahadevself.com", "read as a website"),),
        matches=({"kind": "domain", "tier": "exact"},),
        channels=({"channel_id": 1, "risk_score": 85},),
        shared=({"value": "x.com", "exclusivity": 0.9},),
        statuses={"a.com": "live"}, suggestions=("mahadevself.in",),
        notes=("capped at 12",), searched=743931, sweep_total=2,
        message_total=17, searched_message_text=True)


def test_a_search_survives_the_round_trip_unchanged():
    """`wire` is the one definition both sides use. If it loses a field, the page loses a
    finding — and an empty section that arrives as a missing one reads as "never searched"."""
    before = _sample()
    after = wire.search_from_json(wire.search_to_json(before))
    assert after.raw == before.raw
    assert [(s.kind, s.total, s.corpus, s.searched, s.note) for s in after.sections] == \
           [(s.kind, s.total, s.corpus, s.searched, s.note) for s in before.sections]
    assert [(g.kind, g.value, g.why) for g in after.readings] == \
           [(g.kind, g.value, g.why) for g in before.readings]
    for field in ("statuses", "notes", "searched", "sweep_total", "message_total",
                  "searched_message_text"):
        assert getattr(after, field) == getattr(before, field), field


def test_a_section_that_was_not_searched_stays_distinguishable_from_an_empty_one():
    """Two different claims. "Nothing matched" and "nobody looked" must not merge."""
    after = wire.search_from_json(wire.search_to_json(_sample()))
    by_kind = {s.kind: s for s in after.sections}
    assert by_kind["domain"].searched is True
    assert by_kind["apk_sha256"].searched is False


def test_every_field_of_the_result_is_on_the_wire():
    """A field added to UniversalSearch and not to `wire` is silently dropped in transit."""
    import dataclasses
    on_wire = set(wire.search_to_json(_sample()))
    declared = {f.name for f in dataclasses.fields(UniversalSearch)}
    assert declared <= on_wire, declared - on_wire


def test_the_channel_projection_carries_risk_provenance():
    """Both backends serve channels through this, so neither can hand on a bare score."""
    row = {"channel_id": 1, "risk_score": 12, "classifier_result": "Low Risk",
           "manual_risk_score": 85, "manual_classifier_result": "High Risk (Gambling)",
           "manual_risk_by": "asha"}
    out = wire.channel_to_json(row)
    assert out["risk_score"] == 85 and out["risk_source"] == "analyst"
    assert out["risk_set_by"] == "asha"
    assert out["status"]["state"] == "unchecked", "nobody has looked is not 'live'"
