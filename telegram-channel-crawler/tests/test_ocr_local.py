"""Starting OCR readers on the console's own machine.

This spawns processes on the host the whole system runs on, so the tests that matter are the
ones proving a refusal never reaches the spawner.
"""

import pathlib

import pytest

from crawler.application import ocr_local_use_case as ocr_local
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.ocr_queue import OcrQueueError
from crawler.domain.policy.permissions import NotAuthorized

ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN, display_name="", is_active=True)
ANALYST = Analyst(analyst_id=2, username="asha", role=Role.ANALYST, display_name="", is_active=True)


class Fleet:
    """Records what it was asked to do. Spawns nothing."""

    def __init__(self, cores=16, load=0.0, ram=32_000, tesseract="tesseract 5.3.4",
                 api_reachable=True):
        self._cap = {"cores": cores, "load_average": load, "available_ram_mb": ram,
                     "recommended": 7, "reason": "measured", "tesseract": tesseract,
                     "api_reachable": api_reachable}
        self.calls = []
        self.live = []

    def capacity(self, api_url=None):
        # Recorded like everything else. A guard that fires after the machine has been
        # measured still reads the machine, and — more to the point — a test that only
        # watches `start` cannot tell the two orderings apart. Caught by mutation: moving
        # `require()` below the capacity check passed the whole file.
        self.calls.append(("capacity",))
        return dict(self._cap)

    def running(self): return list(self.live)

    def start(self, count, *, api_url, token):
        self.calls.append(("start", count, api_url, token))
        self.live = [{"index": i, "pid": 1000 + i} for i in range(count)]
        return count, [f"reader {i} started" for i in range(count)]

    def stop_all(self):
        self.calls.append(("stop", len(self.live)))
        n, self.live = len(self.live), []
        return n


class Workers:
    def __init__(self): self.tokens = []
    def replace_token(self, name, token_hash, created_by=None):
        self.tokens.append((name, token_hash, created_by))
        return 7


class Audit:
    def __init__(self): self.entries = []
    def record(self, actor, action, **kw): self.entries.append((actor.username, action, kw))


def start(actor=ADMIN, count=4, fleet=None, workers=None, audit=None):
    return ocr_local.start(actor, count, fleet=fleet or Fleet(), workers=workers or Workers(),
                           api_url="http://127.0.0.1:8600/ocr", audit=audit)


# ------------------------------------------------------------------ the guard
def test_an_analyst_may_not_start_readers_and_nothing_is_spawned():
    """A check that fires after the spawn is decoration."""
    fleet, workers = Fleet(), Workers()
    with pytest.raises(NotAuthorized):
        start(ANALYST, fleet=fleet, workers=workers)
    assert fleet.calls == [], "the refusal reached the fleet at all"
    assert workers.tokens == [], "a credential was issued to a caller who was refused"


def test_an_analyst_may_not_stop_them_either():
    fleet = Fleet()
    fleet.live = [{"index": 0, "pid": 1}]
    with pytest.raises(NotAuthorized):
        ocr_local.stop(ANALYST, fleet=fleet)
    assert fleet.calls == []


def test_the_guard_fires_before_the_machine_is_even_measured():
    """`require` is the first line, so an unauthorised caller gets "not permitted" rather than
    a message about tesseract that implies it would otherwise have worked."""
    fleet = Fleet(tesseract=None)
    with pytest.raises(NotAuthorized):
        start(ANALYST, fleet=fleet)
    assert fleet.calls == [], "the refusal still measured the machine"


# ------------------------------------------------------------------ refusing to start
def test_without_tesseract_it_refuses_rather_than_starting_readers_that_will_die():
    """Every reader would start, fail on its first image and exit — which from the console is
    indistinguishable from a queue that simply will not drain."""
    fleet = Fleet(tesseract=None)
    with pytest.raises(OcrQueueError, match="tesseract"):
        start(fleet=fleet)
    assert not any(c[0] == "start" for c in fleet.calls), "a doomed reader was spawned"


def test_it_refuses_when_the_pull_api_is_not_answering():
    """Without it a reader starts, fails to claim and retries forever — which reads as a queue
    that will not drain rather than as a service that is down. Measured live: the OCR API on
    8600 was not running when this feature was built."""
    fleet = Fleet(api_reachable=False)
    with pytest.raises(OcrQueueError, match="not answering"):
        start(fleet=fleet)
    assert not any(c[0] == "start" for c in fleet.calls)


def test_a_saturated_machine_recommends_none_and_starting_the_default_refuses():
    """The default is the recommendation, so on a busy box the default is nothing.

    An operator may still ask for readers explicitly (see below) -- the recommendation is
    advice about the crawl's headroom, not a claim that the machine cannot do it.
    """
    fleet = Fleet(cores=4, load=4.0)
    fleet._cap["recommended"] = 0
    fleet._cap["reason"] = "the machine has about 0.0 free core(s) of 4"
    with pytest.raises(OcrQueueError) as exc:
        start(fleet=fleet, count=0)
    # The measurement travels into the refusal rather than being replaced by a generic one:
    # the operator reading this is deciding whether to stop a crawl worker or close something.
    assert "free core" in str(exc.value)
    assert not any(c[0] == "start" for c in fleet.calls), "a reader was spawned anyway"


def test_an_operator_may_overrule_the_recommendation_and_it_is_audited():
    """Their machine, their call. But "somebody deliberately ran more than recommended" is
    exactly what is worth reading back after a slow afternoon, so it is recorded."""
    fleet, audit = Fleet(cores=16, load=0.0), Audit()
    fleet._cap["recommended"] = 2
    result = start(fleet=fleet, count=6, audit=audit)
    assert result["allowed"] == 6, "the operator's choice stands"
    assert result["above_recommended"] is True
    assert audit.entries[0][2]["detail"]["above_recommended"] is True


# ------------------------------------------------------------------ starting
def test_a_request_beyond_what_the_machine_can_run_is_still_capped():
    """The recommendation is overrulable; arithmetic is not. More readers than cores cannot
    read faster, and readers the memory cannot hold get killed mid-image."""
    fleet = Fleet(cores=16, load=0.0)
    result = start(fleet=fleet, count=99)
    assert result["allowed"] == 16 and result["requested"] == 99
    assert "capped at 16" in result["note"], "a silent clamp leaves the operator wrong about it"
    spawn = next(c for c in fleet.calls if c[0] == "start")
    assert spawn[1] == 16


def test_a_fresh_token_is_issued_on_every_start():
    """It is never shown to anybody, so rotating costs nothing and stops the credential
    outliving the processes holding it."""
    workers = Workers()
    start(workers=workers)
    start(workers=workers)
    assert len(workers.tokens) == 2
    assert workers.tokens[0][1] != workers.tokens[1][1]
    assert all(name == ocr_local.WORKER_NAME for name, _h, _b in workers.tokens)


def test_the_token_never_reaches_the_audit_log():
    """Same rule as login codes, 2FA passwords and api_hash."""
    fleet, workers, audit = Fleet(), Workers(), Audit()
    start(fleet=fleet, workers=workers, audit=audit)
    spawned_token = next(c for c in fleet.calls if c[0] == "start")[3]
    assert spawned_token, "the readers were started without a token"
    blob = repr(audit.entries)
    assert spawned_token not in blob
    assert workers.tokens[0][1] not in blob, "the hash is a credential too"


def test_a_refusal_is_audited_not_only_a_success():
    audit = Audit()
    with pytest.raises(OcrQueueError):
        start(fleet=Fleet(tesseract=None), audit=audit)
    assert len(audit.entries) == 1
    assert audit.entries[0][2]["outcome"] == "error"


def test_stopping_reports_how_many_were_running():
    fleet = Fleet()
    start(fleet=fleet, count=3)
    assert ocr_local.stop(ADMIN, fleet=fleet) == {"stopped": 3, "running": 0}


# ------------------------------------------------------------ starting several at once
def test_the_client_script_creates_its_environment_under_a_lock():
    """Several readers start at the same instant and must not race to build the venv.

    Found by running it: starting 2 readers on a checkout with no `.ocr-venv` left **1 alive**.
    Reader 1 saw the directory already there, went to use `pip`, and died on
    `.ocr-venv/bin/pip: No such file or directory` — which reads as a broken install rather
    than as a race. With the lock, 4 readers from a cold start gave 4 alive and 378 images
    read in 30s.

    This is not only the console's problem: `ocr-desktop@.service` is a systemd template that
    starts N copies of this same script, so the shipped desktop client had it too.
    """
    script = (pathlib.Path(__file__).resolve().parents[1] / "ocr_client" / "run.sh").read_text()
    assert "flock" in script, "venv creation must be serialised across concurrent readers"
    assert '[ ! -x "$VENV/bin/python" ]' in script, (
        "test for the interpreter, not the directory: the directory exists from the START of "
        "`python -m venv`, so a directory test is true throughout the window the race lives in")


def test_a_reader_gets_one_ocr_thread_so_copies_do_not_fight_for_cores():
    """Several tesseract processes each taking every core is the one arrangement slower than
    doing nothing. `ocr-desktop@.service` says the same; this is the console's copy of it."""
    adapter = (pathlib.Path(__file__).resolve().parents[1]
               / "crawler" / "adapters" / "ocr_fleet.py").read_text()
    assert 'OMP_THREAD_LIMIT="1"' in adapter


# ------------------------------------------------------------ what the roster reports
def test_the_roster_reports_the_counters_the_repository_actually_returns():
    """The route read `claimed`/`completed`; the repository returns `claimed_total`/
    `completed_total`.

    Both were therefore None on every row and the table showed **0 read** for every desktop --
    including one that had read 217,311 images. A column of zeros reads as "these machines are
    idle", which is the opposite of what it meant, and nothing about the page could reveal it.
    Found while adding local readers, because a reader visibly working still showed 0.
    """
    from crawler.adapters.persistence.postgres.media.ocr_queue_repository import OcrWorkerRepository
    import inspect

    listed = inspect.getsource(OcrWorkerRepository.list_all)
    assert "claimed_total" in listed and "completed_total" in listed

    route = (pathlib.Path(__file__).resolve().parents[1] / "crawler" / "presentation" / "api"
             / "routes" / "control.py").read_text()
    assert '"claimed": w.get("claimed_total")' in route
    assert '"completed": w.get("completed_total")' in route
