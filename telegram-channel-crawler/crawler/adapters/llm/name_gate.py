"""Is a channel in the crawl's scope, judged from its name.

`frontier.decide_niche` owns the rule; this supplies the tunables and the model behind it.
The judge is built once per process and cached, because a cold first call costs ~24s while
LM Studio caches the prompt prefix.
"""

import config
from crawler.adapters.llm.lmstudio import LmStudioNameJudge
from crawler.domain.policy import frontier


class NameGateUnavailable(RuntimeError):
    """The gate has stopped answering, and the crawl must not carry on without it.

    There is no keyword list behind it any more. A worker that keeps going while every name
    comes back undecided is a worker that skips every channel it meets — the crawl stops
    expanding with nothing failing and no task recording why, and the first sign would be
    somebody noticing weeks of missing evidence. Stopping is louder and cheaper.
    """


#: The name gate, built once per worker process. Lazy because building it reads the prompt
#: file, and a worker running with the filter switched off should not need it to exist.
_NAME_JUDGE = None


_NAME_JUDGE_BUILT = False


def name_judge():
    """The `NameJudge` this worker asks, or None when the filter is switched off.

    Composition root, the same job this module already does for `config` values. A gate that
    cannot be *built* — a missing prompt file, say — is fatal rather than ignored: with no
    fallback rule, carrying on would mean skipping every channel discovered for the rest of
    the run.
    """
    global _NAME_JUDGE, _NAME_JUDGE_BUILT
    if _NAME_JUDGE_BUILT:
        return _NAME_JUDGE
    if not config.ENFORCE_NICHE_FILTER:
        _NAME_JUDGE_BUILT = True
        print("[name-gate] ENFORCE_NICHE_FILTER is off; everything discovered is queued")
        return None

    prompt = ""
    if config.NAME_GATE_SEND_PROMPT:
        with open(config.NAME_GATE_PROMPT_FILE, encoding="utf-8") as f:
            prompt = f.read()
    _NAME_JUDGE = LmStudioNameJudge(
        url=config.NAME_GATE_URL, model=config.NAME_GATE_MODEL, prompt=prompt,
        timeout=config.NAME_GATE_TIMEOUT, send_prompt=config.NAME_GATE_SEND_PROMPT,
        attempts=config.NAME_GATE_ATTEMPTS, retry_delay=config.NAME_GATE_RETRY_DELAY)
    _NAME_JUDGE_BUILT = True
    print(f"[name-gate] {config.NAME_GATE_MODEL} at {config.NAME_GATE_URL}"
          f"{'' if config.NAME_GATE_SEND_PROMPT else ' (using the server preset)'}")
    return _NAME_JUDGE


def matches_niche(title, description):
    """Whether a channel is in the crawl's scope, from its name.

    The model decides and nothing else does: `NICHE_KEYWORDS` was removed on 2026-09-02
    because 76% of confirmed gambling channels were invisible to it. `frontier.decide_niche`
    owns the rule and argues the cost of that; this supplies the tunables and the adapter, the
    same pattern `_retry_delay` uses for `config.RETRY_DELAY_SECONDS`.

    Raises `NameGateUnavailable` once the gate has given up on `NAME_GATE_UNDECIDED_LIMIT`
    names. Deliberately an exception rather than a return value: every caller already treats a
    False as "skip this channel and carry on", which is exactly the behaviour that must not
    continue when the reason is that nothing is answering.
    """
    judge = name_judge()
    judged = None
    if judge is not None:
        # The port's contract is that this never raises. Belt and braces anyway: a crawl must
        # not end because a local HTTP server did something unexpected.
        try:
            judged = judge.judge(f"{title or ''} {description or ''}".strip())
        except Exception as exc:  # noqa: BLE001 - see above
            print(f"[name-gate] judge raised: {exc}")
            judged = None

        limit = config.NAME_GATE_UNDECIDED_LIMIT
        if limit and judge.stats()["undecided"] >= limit:
            raise NameGateUnavailable(
                f"the name gate has not answered for {limit} channels. Nothing decides what "
                f"is in scope, so every discovery would be skipped. Check LM Studio at "
                f"{config.NAME_GATE_URL}.")

    return frontier.decide_niche(judged=judged, enforce=config.ENFORCE_NICHE_FILTER)
