"""Run lifecycle across both stores a run occupies.

A "run" is not one thing in one place: it is a PostgreSQL schema and a folder under
`outputs/`. Creating or destroying one has to touch both or leave the system inconsistent —
a dropped schema with its exports still on disk looks like a run that half exists.

It was three stores until 2026-08-10. The third was a ClickHouse database, and ClickHouse
was never running: every call here was a no-op that logged a connection failure.

Lifted verbatim from the Control Center's `_create_run` / `_reset_run` / `_delete_run` /
`_clone_run` helpers. It sits directly under `adapters/` rather than under
`adapters/persistence/postgres/` because it deliberately spans stores.

Not a permission boundary — `crawler.application.run_admin` guards these.
"""


import db_pg






def _forget_in_index(run):
    """Drop this run's contribution to `intel`, and any entity left with no evidence at all.

    Runs after the schema is gone rather than before, so a failed drop does not leave the
    index emptied for data that still exists — the recoverable order.
    """
    with db_pg.get_db() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM intel.observations WHERE campaign = %s", (run,))
            cur.execute("""
                DELETE FROM intel.entities e
                 WHERE NOT EXISTS (SELECT 1 FROM intel.observations o
                                    WHERE o.entity_id = e.entity_id)""")
        conn.commit()


class RunLifecycle:
    """Create, reset, delete and clone runs.

    `outputs_root` is injected so a test can point it at a temp directory instead of the
    real `outputs/` — deleting a run does `shutil.rmtree`, which is not something to
    exercise against the workspace.
    """

    def __init__(self, outputs_root):
        self._outputs_root = outputs_root

    def _outputs_for(self, run):
        return self._outputs_root / (run or db_pg.DEFAULT_RUN)


    def reset(self, run):
        """Empty a run's data, keeping the run itself. Returns the table count emptied."""
        tables = db_pg.reset_run(run)
        _forget_in_index(run)
        return tables




    def stats(self, run):
        """Channel, task and bot counts for one run. Zeros when its schema has no tables yet.

        Takes a connection from `db_pg.get_db`, which is the point of moving it. The `db_pg`
        version called `psycopg2.connect(config.DB_DSN)` directly and closed it in a `finally`
        — a second connection path that went around `adapters/persistence/postgres/
        connection.py`, where connection scope is decided. It resolved the schema correctly,
        so this is not the run-less defect that the six deleted functions had; it is the last
        place that opened a connection of its own without saying why.

        The `information_schema` probe stays. A run whose schema exists but has no tables is a
        real state — `create_run` makes the schema first — and querying `channels` there
        raises `UndefinedTable` rather than returning zero.
        """
        schema = db_pg.schema_for_run(run)
        stats = {"channels": 0, "tasks": 0, "pending": 0, "bots": 0}
        with db_pg.get_db(run=run) as conn:
            with conn.cursor() as cur:
                cur.execute("""SELECT 1 FROM information_schema.tables
                                WHERE table_schema = %s AND table_name = 'channels'""",
                            (schema,))
                if not cur.fetchone():
                    return stats
                cur.execute("SELECT count(*) FROM channels")
                stats["channels"] = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM crawl_tasks")
                stats["tasks"] = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM crawl_tasks WHERE status = 'PENDING'")
                stats["pending"] = cur.fetchone()[0]
                cur.execute("SELECT count(*) FROM bots")
                stats["bots"] = cur.fetchone()[0]
        return stats
