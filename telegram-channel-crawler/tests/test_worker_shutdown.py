"""A stopping worker hands its claim back, and for months it could not.

The `finally` in `worker.main` called `db.release_claim(conn, ...)` with the connection from
`with run_connection(run) as conn:` — a block that sits *inside* the `try`, so it unwinds before the
`finally` runs and `conn` is closed by the time the release is attempted. Every attempt failed
with "connection already closed": 33 of them across four worker logs, and **zero** successes.

Nothing noticed, because the six-hour lease in `release_abandoned_claims` eventually recovered
each task. What it cost in the meantime is the quiet part: `open_fetch_task` refuses to queue a
channel that already has an open task, so every worker stop stranded whatever was mid-fetch for
six hours, and the Control Center showed a row CLAIMED by an account with no worker behind it.
Six were sitting like that when an operator asked why nothing was moving.
"""

import ast
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _main_finally():
    """The `finally` block of `worker.main`, as source."""
    tree = ast.parse((ROOT / "crawler" / "presentation" / "cli"
                      / "crawl_worker.py").read_text())
    main = next(node for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and node.name == "main")
    handler = next(node for node in ast.walk(main)
                   if isinstance(node, ast.Try) and node.finalbody)
    return "\n".join(ast.unparse(stmt) for stmt in handler.finalbody)


def test_the_shutdown_release_opens_its_own_connection():
    """The one that was broken. Reusing the crawl loop's connection cannot work: the `with`
    that owns it has already exited by the time this runs."""
    body = _main_finally()
    assert "release_claim" in body, "a stopping worker no longer hands its claim back"
    assert "run_connection" in body, (
        "release_claim is being called on a connection this block does not own. The "
        "`with run_connection(...)` in the try has already closed it — that is the bug this test "
        "exists for, and it failed silently 33 times.")


def test_the_release_is_best_effort():
    """A shutdown that cannot reach the database must still shut down."""
    body = _main_finally()
    assert "except" in body, "the release must not be able to block a shutdown"


def test_stopping_a_worker_waits_for_it_to_release():
    """`stop_worker` sends SIGINT and then escalates to SIGKILL. One second was enough only
    because the release had never actually run; it now opens a connection and does a round
    trip, and being killed mid-release puts the task straight back to where this started."""
    source = (ROOT / "crawler" / "adapters" / "worker_supervisor.py").read_text()
    start = source.index("def stop_worker(")
    body = source[start:start + 1600]
    assert "_wait_for_exit" in body, (
        "stop_worker no longer gives the worker time to hand its claim back before SIGKILL")
    assert "time.sleep(1)" not in body, body[:400]
