"""Connection scoping.

Two things are checked here, and neither needs a live database:

1. `run_connection` refuses a missing run. That is the whole reason this module exists —
   `run_connection(DEFAULT_RUN)` silently falls back to a process-wide global, which with
   several analysts in one server process means one analyst's selection redirects
   another's queries.
2. The run-to-schema mapping is the only one. It exists
   during the migration; if they ever disagree, two code paths point at different schemas
   for the same run name, which would be invisible in production. This test is the reason
   that cannot happen quietly.
"""

import pytest

from crawler.adapters.persistence.postgres.connection import sanitize_run_name
from crawler.adapters.persistence.postgres.connection import schema_for_run
from crawler.adapters.persistence.postgres import connection as conn_mod

RUN_NAMES = [
    "default",
    "freshrun",
    "r_29th_jul",
    "29th_jul",              # leading digit — must get the r_ prefix
    "  Mixed Case Run  ",
    "weird!!name@@here",
    "a" * 60,                # over the 40-char cap
    "__leading_underscores__",
    "trailing---dashes---",
]


def test_the_legacy_module_re_exports_rather_than_reimplements():
    """There is one definition, and this is what stops a second one reappearing.

    A second copy of either would let two code paths resolve the same run differently. This compared
    them for drift. Comparing outputs cannot tell a shared function from two that happen to
    agree today, so it checks identity: same object, or somebody has copied it back.
    """
    assert schema_for_run is conn_mod.schema_for_run
    assert sanitize_run_name is conn_mod.sanitize_run_name


@pytest.mark.parametrize("run", RUN_NAMES)
def test_the_mapping_holds_for_awkward_names(run):
    assert conn_mod.schema_for_run(run) == schema_for_run(run)


def test_the_default_run_maps_to_the_public_schema():
    assert conn_mod.schema_for_run("default") == "public"
    assert conn_mod.schema_for_run(None) == "public"


@pytest.mark.parametrize("reserved", ["pg_catalog", "pg_toast", "information_schema"])
def test_reserved_schema_names_are_refused(reserved):
    with pytest.raises(ValueError):
        conn_mod.sanitize_run_name(reserved)


@pytest.mark.parametrize("empty", ["", "   ", "!!!", "@@@", None])
def test_a_run_name_with_no_usable_characters_is_refused(empty):
    with pytest.raises(ValueError):
        conn_mod.sanitize_run_name(empty)


# ------------------------------------------------------- no ambient run fallback
@pytest.mark.parametrize("missing", [None, "", "   "])
def test_run_connection_refuses_a_missing_run(missing):
    """The bug this module exists to prevent: a forgotten run= must fail loudly, not
    silently read whichever run some other analyst selected last."""
    with pytest.raises(ValueError) as exc:
        with conn_mod.run_connection(missing):
            pass
    assert "run is required" in str(exc.value)


def test_the_refusal_explains_where_the_run_should_come_from():
    """The message has to be actionable — a bare 'run is required' sends the reader
    looking for a global to set, which is exactly the wrong fix."""
    with pytest.raises(ValueError) as exc:
        with conn_mod.run_connection(None):
            pass
    message = str(exc.value)
    assert "no ambient" in message.lower()
    assert "session" in message.lower()


def test_run_connection_validates_the_run_before_opening_a_socket(monkeypatch):
    """A bad run name must be rejected without a connection attempt, so a typo surfaces
    as a ValueError rather than a confusing database error."""
    def _explode(*args, **kwargs):
        raise AssertionError("should not have tried to connect")

    monkeypatch.setattr(conn_mod.psycopg2, "connect", _explode)
    with pytest.raises(ValueError):
        with conn_mod.run_connection("!!!"):
            pass


# ------------------------------------------------------------------- search paths
def test_search_paths_are_built_as_expected(monkeypatch):
    """Captures the libpq options string without a database, so the registry and run
    scopes cannot silently start pointing at the same place."""
    seen = {}

    class _FakeConn:
        def commit(self):
            pass

        def close(self):
            pass

    def _fake_connect(dsn, options=None):
        seen["dsn"] = dsn
        seen["options"] = options
        return _FakeConn()

    monkeypatch.setattr(conn_mod.psycopg2, "connect", _fake_connect)

    with conn_mod.run_connection("r_29th_jul", dsn="postgresql://x/y"):
        pass
    assert seen["options"] == "-c search_path=r_29th_jul,public"

    with conn_mod.run_connection("default", dsn="postgresql://x/y"):
        pass
    assert seen["options"] == "-c search_path=public"

    with conn_mod.registry_connection(dsn="postgresql://x/y"):
        pass
    assert seen["options"] == "-c search_path=registry,public"
