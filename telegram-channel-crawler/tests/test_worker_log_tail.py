"""Tailing a running worker's log.

The panel is polled while an analyst watches it, so the two things that matter are that a poll
costs the new output rather than the whole file, and that a line still being written is never
reported as a line.
"""

import pytest
from fastapi.testclient import TestClient

from crawler.adapters import worker_supervisor as process_manager
from crawler.domain.entities.analyst import Analyst, Role
from crawler.presentation.api import app as api, deps, security

ADMIN = Analyst(analyst_id=1, username="admin", role=Role.ADMIN, display_name="", is_active=True)
ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST, display_name="", is_active=True)


@pytest.fixture
def logs(tmp_path, monkeypatch):
    """A run directory of our own, so nothing here reads or writes the real one."""
    monkeypatch.setattr(process_manager, "RUN_DIR", tmp_path)
    return tmp_path / "crawler_worker_probe.log"


def tail(offset=None, **kw):
    return process_manager.tail_log("probe", offset, **kw)


# ------------------------------------------------------------------ reading the file
def test_a_cold_read_seeks_from_the_end_instead_of_reading_the_file(logs, monkeypatch):
    """The live logs are over a megabyte each after a few hours.

    `get_worker_status` used to run `readlines()` over every account's log to build a 60-line
    tail, so one Control Center load read about 4 MB to throw all but 240 lines away. A tail
    that gets slower the longer a worker runs is one that stops being used.
    """
    logs.write_text("filler\n" * 200_000 + "the end\n")
    opened = []
    real_open = open

    def watched(path, *a, **k):
        opened.append((str(path), a[0] if a else k.get("mode", "r")))
        return real_open(path, *a, **k)

    monkeypatch.setattr("builtins.open", watched)
    result = tail()
    assert result["lines"][-1] == "the end"
    assert len(result["lines"]) == process_manager.LOG_TAIL_LINES
    assert opened and opened[0][1] == "rb", "must read bytes and seek, not decode the file"
    # The proof it seeked: it returned the tail without the whole file's worth of lines.
    assert result["offset"] == logs.stat().st_size


def test_the_status_snapshot_reads_the_tail_rather_than_the_file(logs, monkeypatch):
    """The wiring, not just the reader.

    `tail_log` being cheap buys nothing while `get_worker_status` still runs `readlines()`, and
    that is the call the Control Center makes once per account on every load. Caught by
    mutation: restoring the old body left every other test in this file passing.
    """
    logs.write_text("filler\n" * 200_000 + "last\n")
    modes = []
    real_open = open
    monkeypatch.setattr("builtins.open",
                        lambda path, *a, **k: (modes.append(a[0] if a else k.get("mode", "r")),
                                               real_open(path, *a, **k))[1])
    status = process_manager.get_worker_status("probe")
    assert status["log_tail"][-1] == "last"
    assert "r" not in modes, "the log was opened in text mode, so the whole file was decoded"
    assert modes.count("rb") == 1


def test_an_offset_returns_only_what_arrived_since(logs):
    logs.write_text("one\ntwo\n")
    first = tail()
    assert first["lines"] == ["one", "two"]
    logs.write_text("one\ntwo\nthree\n")
    second = tail(first["offset"])
    assert second["lines"] == ["three"], "a poll must not repeat what the caller already has"


def test_nothing_new_is_an_empty_list_and_the_same_offset(logs):
    logs.write_text("one\n")
    first = tail()
    again = tail(first["offset"])
    assert again["lines"] == [] and again["offset"] == first["offset"]


def test_a_line_still_being_written_is_held_back(logs):
    """A worker writes a line in more than one syscall, so a poll can land mid-line.

    Consuming it would return the rest of the line as a line of its own on the next poll, and
    the panel would show one message split across two rows with nothing to say it happened.
    """
    logs.write_text("done\n")
    first = tail()
    with logs.open("a") as f:
        f.write("half a li")
    mid = tail(first["offset"])
    assert mid["lines"] == [], "half a line is not a line"
    assert mid["offset"] == first["offset"], "the offset must not move past the newline"

    with logs.open("a") as f:
        f.write("ne\n")
    rest = tail(mid["offset"])
    assert rest["lines"] == ["half a line"], "and it arrives whole once it is finished"


def test_a_restarted_worker_is_reported_as_rotated(logs):
    """The file shrank, so the offset points past the end of a file that is not the same one.

    Said explicitly rather than silently starting over: what came before is gone, and a reader
    who is not told will believe the worker simply went quiet.
    """
    logs.write_text("old run line\n" * 5)
    first = tail()
    logs.write_text("fresh\n")
    after = tail(first["offset"])
    assert after["rotated"] is True
    assert after["lines"] == ["fresh"]


def test_more_output_than_one_poll_may_carry_is_capped_and_says_so(logs):
    """A worker printing a long traceback must not be able to hand the browser a megabyte."""
    logs.write_text("\n".join(f"line{i}" for i in range(50_000)) + "\n")
    result = tail(0, max_bytes=2000)
    assert result["skipped"] is True
    assert 0 < len(result["lines"]) < 400
    assert result["lines"][-1] == "line49999", "the cap drops the oldest, never the newest"


def test_a_worker_that_never_ran_here_says_missing_not_empty(logs):
    """Different claims. Empty means it ran and printed nothing."""
    absent = process_manager.tail_log("never-started")
    assert absent["missing"] is True and absent["lines"] == []


def test_the_allowlist_is_built_from_the_files_that_exist(logs):
    """`_log_file` interpolates the session name into a path, so the name is never trusted."""
    logs.write_text("x\n")
    (logs.parent / "crawler_worker_other.log").write_text("y\n")
    (logs.parent / "crawler_worker_old.prev.log").write_text("z\n")
    found = process_manager.sessions_with_logs()
    assert found == {"probe", "other"}, "a rotated .prev.log is not a session"


# ------------------------------------------------------------------ over HTTP
@pytest.fixture
def client(logs, monkeypatch):
    logs.write_text("hello\n")
    monkeypatch.setattr(deps, "workers", lambda: process_manager)
    yield TestClient(api.app)
    api.app.dependency_overrides.clear()


def as_(principal):
    api.app.dependency_overrides[security.actor] = lambda: principal


def test_an_analyst_may_not_read_a_worker_log(client):
    """Same guard as the roster: a pid and a session name are admin-shaped."""
    as_(ANALYST)
    assert client.get("/api/workers/probe/log").status_code == 403


def test_an_admin_tails_it_and_gets_an_offset_to_come_back_with(client):
    as_(ADMIN)
    body = client.get("/api/workers/probe/log").json()
    assert body["session"] == "probe" and body["lines"] == ["hello"]
    assert client.get(f"/api/workers/probe/log?offset={body['offset']}").json()["lines"] == []


def test_a_session_with_no_log_here_is_a_404_not_an_empty_tail(client):
    as_(ADMIN)
    assert client.get("/api/workers/not-a-session/log").status_code == 404


def test_a_crafted_session_name_cannot_address_a_file_outside_the_run_directory(client):
    """The allowlist, not path sanitising.

    **The obvious form of this test does not test anything.** `client.get(".../../../etc/passwd/log")`
    returns 200, because httpx normalises the path before it is sent and the request that
    arrives is `/etc/passwd/log`, which the SPA catch-all answers with the console's HTML.
    Verified over a real socket with `curl --path-as-is`: all three encodings 404. So this
    sends the traversal in a form the client cannot collapse, and asserts on the payload.
    """
    as_(ADMIN)
    for name in ("..%2f..%2fetc%2fpasswd", "....//....//etc/passwd", "run/crawler_worker_probe"):
        response = client.get(f"/api/workers/{name}/log")
        assert response.status_code == 404, name
        assert "lines" not in response.text, f"{name} reached the reader"
