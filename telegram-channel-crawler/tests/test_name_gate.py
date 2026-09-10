"""The name gate: a local model reads a channel name, and what happens when it does not.

The gate decides whether the crawl follows a channel it has never read. Two things about it
are worth holding in place:

1. **A model that cannot answer must not silently change what the crawl collects.** Reading
   "no answer" as *skip* stops the crawl expanding with nothing erroring, nothing failing and
   no task recording it. Reading it as *crawl* spends `INVITE_CHECKS_PER_HOUR` — five an hour,
   the most ban-prone call the crawler makes — on junk. Falling back to the keyword list is
   neither, and is the behaviour this replaced.

2. **The adapter never raises.** A crawl must not end because a local HTTP server was busy.

None of these tests need a model, a network or a database.
"""

import json
import pytest

from crawler.adapters.llm import name_gate
from crawler.adapters.llm.lmstudio import LmStudioNameJudge, read_verdict
from crawler.domain.policy import frontier


# ------------------------------------------------------------------ the rule (pure)
@pytest.mark.parametrize(("judged", "expected"), [
    (True, True),
    (False, False),
    (None, False),   # no opinion is a skip -- there is no second reading any more
])
def test_only_the_model_decides(judged, expected):
    assert frontier.decide_niche(judged=judged, enforce=True) is expected


def test_no_opinion_is_a_skip_and_that_is_deliberate():
    """`NICHE_KEYWORDS` was deleted on 2026-09-02 — 76% of confirmed gambling channels were
    invisible to it — so there is nothing to fall back to.

    The alternative is worse: treating no opinion as *crawl* spends INVITE_CHECKS_PER_HOUR,
    five an hour and the most ban-prone call the crawler makes, on whatever arrived while the
    model was down. A flood wait costs hours; a skipped channel costs one channel.

    What makes it survivable is that it is not silent — see the undecided brake below.
    """
    assert frontier.decide_niche(judged=None, enforce=True) is False


def test_the_keyword_rule_is_gone():
    """It was rejecting the channels this gate exists to catch, and a rule left importable is
    one the next caller will reach for."""
    assert not hasattr(frontier, "matches_niche")

    import config
    assert not hasattr(config, "NICHE_KEYWORDS")


@pytest.mark.parametrize("judged", [True, False, None])
def test_the_global_switch_still_wins(judged):
    """ENFORCE_NICHE_FILTER=False means crawl everything, and predates all of this. It is now
    the only switch: NAME_GATE_ENABLED was a second one that interacted confusingly."""
    assert frontier.decide_niche(judged=judged, enforce=False) is True


# ------------------------------------------------------- reading what the model said
@pytest.mark.parametrize(("answer", "expected"), [
    ("yes", True), ("no", False), ("Yes.", True), ("NO", False), (" yes \n", True),
    ("", None), ("   ", None), (None, None), ("maybe", None), ("I think no", None),
    ("unsure", None), ("yes or no", True),
])
def test_a_reply_is_read_or_refused_never_guessed(answer, expected):
    assert read_verdict(answer) is expected


def test_a_verdict_is_anchored_at_the_start_of_the_reply():
    """The prompt's own text contains both words, so a model echoing an instruction back must
    not be read as a verdict. Searching rather than anchoring would score
    "Reply with exactly one word: yes or no" as a yes."""
    assert read_verdict("Reply with exactly one word, lower case: yes") is None


# --------------------------------------------------------------- the adapter's contract
class FakeHttp:
    """Stands in for the LM Studio endpoint. Records what was sent."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.sent = []

    def __call__(self, request, timeout=None):
        self.sent.append(json.loads(request.data))
        reply = self.answers.pop(0) if self.answers else "yes"
        if isinstance(reply, Exception):
            raise reply
        return _Response({"choices": [{"message": {"content": reply}}]})


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def judge_with(monkeypatch, http, **kwargs):
    monkeypatch.setattr("crawler.adapters.llm.lmstudio.urllib.request.urlopen", http)
    return LmStudioNameJudge(url="http://localhost:1234", model="m", prompt="P", **kwargs)


def test_a_connection_failure_is_no_opinion_not_an_exception(monkeypatch):
    """A crawl must not end because a local server was not listening."""
    judge = judge_with(monkeypatch, FakeHttp(OSError("connection refused")), attempts=1)
    assert judge.judge("REDDY ANNA") is None
    assert judge.stats()["failed"] == 1


def test_an_unreadable_reply_is_no_opinion(monkeypatch):
    """Not a guess. A gate that guesses silently changes what the corpus contains."""
    judge = judge_with(monkeypatch, FakeHttp("I am not sure about this one"), attempts=1)
    assert judge.judge("Feds") is None


def test_reasoning_is_switched_off_on_every_request(monkeypatch):
    """Measured against gemma-4-e4b: with reasoning on, an ambiguous name burned the whole
    answer budget thinking and returned an EMPTY string with finish_reason 'length' — failing
    on exactly the hard names the gate exists for. This is not an optional tuning knob."""
    http = FakeHttp("yes")
    judge_with(monkeypatch, http).judge("REDDY ANNA")
    assert http.sent[0]["reasoning_effort"] == "none"
    assert http.sent[0]["temperature"] == 0


def test_the_prompt_is_sent_from_here_by_default(monkeypatch):
    """Rather than relying on an LM Studio preset, which is invisible state: somebody editing
    it in the GUI would change what the crawl treats as in scope, unrecorded."""
    http = FakeHttp("yes")
    judge_with(monkeypatch, http).judge("REDDY ANNA")
    roles = [m["role"] for m in http.sent[0]["messages"]]
    assert roles == ["system", "user"]
    assert http.sent[0]["messages"][0]["content"] == "P"


def test_the_server_preset_can_be_used_instead(monkeypatch):
    http = FakeHttp("yes")
    judge_with(monkeypatch, http, send_prompt=False).judge("REDDY ANNA")
    assert [m["role"] for m in http.sent[0]["messages"]] == ["user"]


def test_a_verdict_is_asked_for_once(monkeypatch):
    """At two to three seconds a call, and with the same handle reached from several channels,
    not caching would be the largest cost this adds."""
    http = FakeHttp("yes", "no")
    judge = judge_with(monkeypatch, http)
    assert judge.judge("REDDY ANNA") is True
    assert judge.judge("REDDY ANNA") is True, "the second answer must not have been requested"
    assert len(http.sent) == 1
    assert judge.stats()["cached"] == 1


def test_a_failure_is_not_cached(monkeypatch):
    """The server may be back on the next call. A cached "no opinion" would keep the gate
    degraded long after the model returned, which is the silent-failure shape again."""
    http = FakeHttp(OSError("down"), "yes")
    judge = judge_with(monkeypatch, http, attempts=1)
    assert judge.judge("REDDY ANNA") is None
    assert judge.judge("REDDY ANNA") is True
    assert len(http.sent) == 2


def test_an_empty_name_is_no_opinion_and_costs_no_call(monkeypatch):
    """No name is not evidence of anything, and it is not worth 2.5 seconds to confirm."""
    http = FakeHttp("yes")
    judge = judge_with(monkeypatch, http)
    assert judge.judge("") is None
    assert judge.judge("   ") is None
    assert http.sent == []


def test_a_runaway_title_is_capped_before_it_is_sent(monkeypatch):
    """A title can be thousands of characters. Past a couple of hundred there is no more
    signal, and every token is paid for at six a second."""
    http = FakeHttp("no")
    judge_with(monkeypatch, http).judge("x" * 5000)
    assert len(http.sent[0]["messages"][-1]["content"]) <= 200


def test_whitespace_is_collapsed_so_two_spellings_share_a_cache_entry(monkeypatch):
    http = FakeHttp("yes")
    judge = judge_with(monkeypatch, http)
    judge.judge("REDDY  ANNA")
    judge.judge("REDDY ANNA")
    assert len(http.sent) == 1


# ------------------------------------------------------------------ the shipped prompt
def test_the_prompt_ships_with_the_repository():
    """`config.NAME_GATE_PROMPT_FILE` points at it, and a worker reads it at startup."""
    import config
    from pathlib import Path

    prompt = Path(config.NAME_GATE_PROMPT_FILE)
    assert prompt.is_file(), f"{prompt} is missing; the gate cannot send a prompt"
    text = prompt.read_text()
    # The output contract, without which the parser has nothing to read.
    assert "yes" in text and "no" in text
    # Crypto is the largest source of wasted crawl and the prompt has to say so.
    assert "crypto" in text.lower()


# ------------------------------------------------- starting several workers at once
def test_schema_ddl_is_serialised_across_workers():
    """Every worker runs SCHEMA and MIGRATIONS at startup, and they are long runs of
    CREATE/ALTER holding ACCESS EXCLUSIVE locks.

    Four workers started together on 2026-09-02 and three died before reaching the queue:
    "deadlock detected ... Process A waits for AccessExclusiveLock on relation X; blocked by
    process B", with B waiting on A. Pressing "Start all" in the Control Center is enough to
    reach it. A source check, because reproducing a deadlock in a test is a race by
    construction — what must not silently disappear is the lock.
    """
    import pathlib

    source = pathlib.Path(__file__).resolve().parents[1].joinpath(
        "crawler", "adapters", "persistence", "postgres", "schema.py").read_text()
    start = source.index("def init_db(")
    body = source[start:source.index("def reset_run(", start)]
    assert "pg_advisory_lock" in body, (
        "init_db no longer serialises its DDL, so concurrent worker starts can deadlock")
    # Not `pg_try_advisory_lock`: the loser must WAIT and then apply the DDL, not skip it and
    # carry on against a schema that may be a column short.
    assert "pg_try_advisory_lock" not in body, body[body.index("advisory"):][:200]


# ------------------------------------------- a gate that stops answering stops the worker
def test_a_name_is_retried_before_it_is_given_up_on(monkeypatch):
    """One unanswered call is now one channel not crawled, and the usual causes are transient
    and local — a model still loading, a request arriving mid-generation."""
    monkeypatch.setattr("crawler.adapters.llm.lmstudio.time.sleep", lambda _s: None)
    http = FakeHttp(OSError("busy"), OSError("busy"), "yes")
    judge = judge_with(monkeypatch, http, attempts=3, retry_delay=0)
    assert judge.judge("REDDY ANNA") is True
    assert len(http.sent) == 3


def test_giving_up_on_a_name_is_counted_and_not_silent(monkeypatch, capsys):
    """A run of these is the crawl quietly ceasing to expand, which is the failure this
    design is most likely to cause and the hardest to see."""
    monkeypatch.setattr("crawler.adapters.llm.lmstudio.time.sleep", lambda _s: None)
    judge = judge_with(monkeypatch, FakeHttp(*[OSError("down")] * 3), attempts=3)
    assert judge.judge("REDDY ANNA") is None
    assert judge.stats()["undecided"] == 1
    assert "UNDECIDED" in capsys.readouterr().out


def test_a_worker_stops_rather_than_crawl_on_with_nothing_deciding(monkeypatch):
    """`matches_niche` raises instead of returning False past the limit.

    Deliberately an exception: every caller already treats False as "skip this channel and
    carry on", and that is exactly what must not continue when the reason is that nothing is
    answering. A worker skipping every discovery looks identical to a worker finding nothing.
    """
    from crawler.presentation.cli import crawl_worker as worker

    class Mute:
        def judge(self, name):
            return None

        def stats(self):
            return {"undecided": 99}

    monkeypatch.setattr(name_gate, "name_judge", lambda: Mute())
    monkeypatch.setattr(worker.config, "ENFORCE_NICHE_FILTER", True)
    monkeypatch.setattr(worker.config, "NAME_GATE_UNDECIDED_LIMIT", 20)
    with pytest.raises(name_gate.NameGateUnavailable):
        name_gate.matches_niche("REDDY ANNA", "")


def test_the_brake_can_be_switched_off(monkeypatch):
    """0 disables it, for an operator who would rather the crawl limped than stopped."""
    from crawler.presentation.cli import crawl_worker as worker

    class Mute:
        def judge(self, name):
            return None

        def stats(self):
            return {"undecided": 99}

    monkeypatch.setattr(name_gate, "name_judge", lambda: Mute())
    monkeypatch.setattr(worker.config, "ENFORCE_NICHE_FILTER", True)
    monkeypatch.setattr(worker.config, "NAME_GATE_UNDECIDED_LIMIT", 0)
    assert name_gate.matches_niche("REDDY ANNA", "") is False


def test_a_worker_below_the_limit_carries_on(monkeypatch):
    from crawler.presentation.cli import crawl_worker as worker

    class Mostly:
        def judge(self, name):
            return None

        def stats(self):
            return {"undecided": 3}

    monkeypatch.setattr(name_gate, "name_judge", lambda: Mostly())
    monkeypatch.setattr(worker.config, "ENFORCE_NICHE_FILTER", True)
    monkeypatch.setattr(worker.config, "NAME_GATE_UNDECIDED_LIMIT", 20)
    assert name_gate.matches_niche("REDDY ANNA", "") is False
