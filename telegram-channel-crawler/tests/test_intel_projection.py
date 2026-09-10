"""The projection that feeds Reverse Lookup.

This exists because of a bug that was invisible for as long as it lasted. `intel` is a
projection of the collection tables, and `project_run("default")` raised

    ValueError: no such run schema: 'default'

because the single-dataset move put `default` in the `public` schema and `_safe_schema`
checked `pg_namespace` for a schema literally called `default`. So the projection had not run
since the merge, nothing else rebuilt it, and Reverse Lookup answered every question from a
frozen snapshot: 33% of domains, 25% of URLs, 41% of phone numbers and 42% of channels were
missing, and every one of those absences was indistinguishable from an honest miss.

The failure mode is the point. A search that returns nothing looks the same whether the value
was never collected or merely never indexed, so nothing about using the page could have
revealed it — it took a user reporting one phone number they knew was there.

These tests need no database: the resolution is checked against `schema_for_run`, which
is the single definition of where a run lives.
"""

import pytest

from crawler.adapters.persistence.postgres.connection import schema_for_run
from crawler.adapters.persistence.postgres.intel import intel_projection as projection


class FakeCursor:
    """Answers the `pg_namespace` probe for a fixed set of schemas."""

    def __init__(self, existing):
        self._existing = existing
        self._row = None

    def execute(self, sql, params=None):
        name = (params or (None,))[0]
        self._row = (name,) if name in self._existing else None

    def fetchone(self):
        return self._row

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeConn:
    def __init__(self, existing=("public", "intel", "media", "registry", "crawl")):
        self.existing = set(existing)

    def cursor(self, *args, **kwargs):
        return FakeCursor(self.existing)


# ------------------------------------------------------------------ the bug this caught
def test_the_default_run_resolves_to_the_public_schema():
    """The regression. `default` is not a schema name; `public` is where it lives, and
    resolving it any other way means the projection never runs for the only dataset there is.
    """
    assert projection._safe_schema(FakeConn(), "default") == "public"


def test_resolution_goes_through_the_one_definition():
    """`schema_for_run` is where "which schema holds this run" is decided. A second copy
    here is exactly how the two came apart in the first place."""
    for run in ("default", None, ""):
        assert projection._safe_schema(FakeConn(), run) == schema_for_run(run)


def test_a_named_run_still_uses_its_own_schema():
    """The multi-run shape is gone but the parameter is still threaded everywhere, so a run
    that does have its own schema must keep working."""
    conn = FakeConn(existing=("public", "freshrun"))
    assert projection._safe_schema(conn, "freshrun") == "freshrun"


def test_a_schema_that_does_not_exist_is_refused():
    """Schema names cannot be parameterised, so only a name Postgres already has may ever be
    interpolated — a whitelist maintained by the database rather than by this module."""
    with pytest.raises(ValueError):
        projection._safe_schema(FakeConn(), "nonesuch")


def test_the_refusal_names_both_the_run_and_the_schema():
    """`no such run schema: 'default'` was true and useless: it named the run, and the thing
    that did not exist was the schema it had been mistaken for."""
    with pytest.raises(ValueError) as caught:
        projection._safe_schema(FakeConn(), "nonesuch")
    message = str(caught.value)
    assert "nonesuch" in message


# ------------------------------------------------------- the sources must stay in step
def test_every_projected_kind_is_in_the_selector_vocabulary():
    """A kind projected under a name `selectors.normalize` does not know would be written to
    the index and never matched by a search."""
    from crawler.domain.policy import selectors as sel

    for kind, _link, _fk, _table, _column in projection._SELECTOR_SOURCES:
        assert sel.is_known(kind), kind


def test_the_projection_and_the_sightings_reader_cover_the_same_kinds():
    """`sightings._MESSAGE_SOURCES` is the reverse of `_SELECTOR_SOURCES`. A kind in one and
    not the other is either indexed with no way back to its messages, or the opposite."""
    from crawler.adapters.persistence.postgres import sightings_repository as sightings

    projected = {kind for kind, *_rest in projection._SELECTOR_SOURCES}
    traceable = set(sightings._MESSAGE_SOURCES)
    assert projected == traceable, (
        f"only projected: {projected - traceable}; only traceable: {traceable - projected}")
