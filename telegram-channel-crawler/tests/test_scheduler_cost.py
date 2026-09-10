"""What `schedule_new_targets` costs per tick.

It runs after **every** completed task, so anything per-candidate inside it is multiplied by
the number of candidates -- 8,167 on the live dataset at the time of writing. Measured there:
one tick took **139 seconds and created 0 tasks**, which was about 90% of every worker's
cycle and left the worker idle on Telegram long enough for the server to drop the connection
("Server closed the connection: 0 bytes read", once per three tasks in every worker log).

After the fixes below: **1.8 seconds**.
"""

import ast
import pathlib

import pytest

from crawler.adapters.persistence.postgres.schema import MIGRATIONS

ROOT = pathlib.Path(__file__).resolve().parents[1]

#: The DDL guards live in their own module, which imports no repository so any of them may
#: depend on it. `ADD COLUMN IF NOT EXISTS` takes an ACCESS EXCLUSIVE lock even as a no-op, so
#: each guard memoises itself, and marks itself only after its own statement.
GUARDS = ROOT / "crawler" / "adapters" / "persistence" / "postgres" / "schema.py"

#: Every `lower(...)` filter `create_resolve_task_if_new` runs, and the index that serves it.
#: A plain index on the column cannot answer these -- Postgres needs the expression indexed.
INDEXED_LOOKUPS = {
    "idx_channels_lower_username": "channels (lower(username))",
    "idx_channel_aliases_lower_alias": "channel_aliases (lower(alias))",
    "idx_observations_lower_identifier": "observations (lower(identifier))",
    "idx_crawl_tasks_lower_target": "crawl_tasks (lower(target_identifier))",
    "idx_resolved_non_channels_lower": "resolved_non_channels (lower(identifier))",
}


@pytest.mark.parametrize("name,target", sorted(INDEXED_LOOKUPS.items()))
def test_every_lower_lookup_in_the_scheduler_loop_has_a_functional_index(name, target):
    """Without these each check is a sequential scan, once per candidate, per tick.

    The `crawl_tasks` one was the most expensive at 2.46ms x 8,167 = 20s: nearly every
    candidate is already queued -- which is exactly why a tick creates nothing -- so nearly
    every candidate ran that scan to completion.
    """
    ddl = MIGRATIONS
    assert name in ddl, f"{name} is not created by MIGRATIONS, so a fresh database lacks it"
    table = target.split(" ", 1)[0]
    assert f"ON {table}" in ddl and target.split("(", 1)[1].rstrip(")") in ddl


def test_the_column_guards_do_not_run_an_alter_table_per_candidate():
    """`ADD COLUMN IF NOT EXISTS` takes an ACCESS EXCLUSIVE lock even as a no-op.

    `create_resolve_task_if_new` called both guards on every call -- 16,334 ALTER TABLEs per
    tick, measured at 17.7s, each one briefly locking the table all four workers claim from.
    They are memoised now, so a connection pays for them once.
    """
    source = GUARDS.read_text()
    for column in ("origin", "params"):
        assert f'(id(conn), "{column}") in _TASK_COLUMNS_ENSURED' in source, (
            f"the {column} guard is not memoised and will run per candidate again")


def test_the_two_guards_are_memoised_separately():
    """One shared flag looks equivalent and is not.

    `request_refetch` calls `ensure_task_params` BEFORE `ensure_task_origin`. With a single
    per-connection flag, the first would mark the connection and the second would skip a guard
    that had never run -- leaving a missing column on exactly the path that needs it. Caught
    while writing the memo, not after.
    """
    source = GUARDS.read_text()
    tree = ast.parse(source)
    marks = [n for n in ast.walk(tree)
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
             and n.func.attr == "add"
             and isinstance(n.func.value, ast.Name)
             and n.func.value.id == "_TASK_COLUMNS_ENSURED"]
    assert len(marks) == 2, "each guard marks itself, or the other one can be skipped unrun"
    keyed = {ast.literal_eval(m.args[0].elts[1]) for m in marks}
    assert keyed == {"origin", "params"}


def test_the_guard_is_marked_only_after_the_statement_succeeds():
    """A failure has to leave the guard armed, or one error disables it for the connection."""
    source = GUARDS.read_text()
    body = source[source.index("def ensure_task_origin"):source.index("def ensure_task_params")]
    alter = body.index("ADD COLUMN IF NOT EXISTS origin")
    mark = body.index('_TASK_COLUMNS_ENSURED.add((id(conn), "origin"))')
    assert mark > alter, "the connection is marked before the ALTER has run"
