"""Postgres connections, scoped explicitly.

**The run is a required argument.** `db_pg.get_db(run=None)` falls back to a module global
`_ACTIVE_RUN`, which means a forgotten `run=` silently reads whatever run was selected
last. In a single-user CLI that is merely surprising; with several analysts sharing one
Streamlit process it is a correctness bug — the global is process-wide, so one analyst's
selection redirects another's queries, and six functions in `db_pg` open their own
connection with no run parameter at all.

So there is no ambient fallback here. `run_connection(run)` raises if `run` is missing,
which turns a silent wrong-schema read into an immediate, obvious error.

Two scopes exist:

- `run_connection(run)` — one crawl dataset, `search_path = <run schema>,public`
- `registry_connection()` — the global `registry` schema: analysts, audit log, cases.
  Deliberately holds no foreign keys into any run schema, so it can move to its own
  database later behind a connection string.
"""

import re
from contextlib import contextmanager

import psycopg2

import config

DEFAULT_RUN = "default"
REGISTRY_SCHEMA = "registry"


def sanitize_run_name(name):
    """Normalise a run name to a safe PostgreSQL identifier ([a-z0-9_], starts alpha).

    Must stay behaviourally identical to `db_pg.sanitize_run_name` while both exist —
    `tests/test_connection.py` asserts they agree, so drift fails the suite rather than
    quietly pointing two code paths at different schemas.
    """
    slug = re.sub(r'[^a-z0-9_]+', '_', (name or "").strip().lower()).strip('_')
    if not slug:
        raise ValueError("Run name must contain letters or digits.")
    if not re.match(r'[a-z_]', slug[0]):
        slug = "r_" + slug
    if slug.startswith("pg_") or slug == "information_schema":
        raise ValueError("Reserved run name.")
    return slug[:40]


def schema_for_run(run):
    """The schema backing a run. The default run is the legacy `public` schema."""
    run = run or DEFAULT_RUN
    return "public" if run == DEFAULT_RUN else sanitize_run_name(run)


@contextmanager
def _connect(search_path, dsn=None):
    """Open a connection with `search_path` bound as a libpq option.

    Set as a connection option rather than a cursor `SET` so no implicit transaction is
    started — callers can still flip `conn.autocommit` before their first query.
    """
    conn = psycopg2.connect(dsn or config.DB_DSN, options=f"-c search_path={search_path}")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@contextmanager
def run_connection(run, *, dsn=None):
    """Connect scoped to one crawl run. `run` is required, by design.

    Passing None raises rather than defaulting: a caller that does not know which run it
    is operating on is a bug, and the old ambient default turned that bug into silent
    cross-run reads and writes.
    """
    if run is None or (isinstance(run, str) and not run.strip()):
        raise ValueError(
            "run is required. There is no ambient active-run fallback here — pass the "
            "run explicitly (from the analyst's session, or a worker's --run)."
        )
    schema = schema_for_run(run)
    search_path = "public" if schema == "public" else f"{schema},public"  # sanitized above
    with _connect(search_path, dsn=dsn) as conn:
        yield conn


@contextmanager
def registry_connection(*, dsn=None):
    """Connect scoped to the global `registry` schema (analysts, audit log, cases)."""
    with _connect(f"{REGISTRY_SCHEMA},public", dsn=dsn) as conn:
        yield conn
