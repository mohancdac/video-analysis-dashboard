"""A `NameJudge` backed by a local model served by LM Studio.

LM Studio exposes an OpenAI-compatible `/v1/chat/completions`, and the interesting properties
are all about it being **local, small and slow**:
"""

import json
import re
import threading
import time
import urllib.error
import urllib.request

#: Longest name sent to the model. A title can be thousands of characters; past a couple of
#: hundred there is no more signal in it, and the cost is paid on every token.
MAX_NAME = 200

#: Enough for "yes"/"no" and nothing else. With reasoning off the model answers in one token;
#: a larger budget only buys room for a model that has started explaining itself.
MAX_ANSWER_TOKENS = 8
# Nothing should degrade beyong this , this is the one stop for deciding on which channels to expand our niche on
# reacd the prompt in the documentation.
FAILURE_REPORT_EVERY = 25

_YES = re.compile(r"^\W*yes\b", re.IGNORECASE)
_NO = re.compile(r"^\W*no\b", re.IGNORECASE)


class LmStudioNameJudge:
    """Asks a local model whether a channel name is in the crawl's scope.

    Answers are cached for the life of the process. The crawl meets the same handle from
    several channels, and a verdict on a name cannot change between two calls a second apart —
    at 2-3 s each, not caching would be the single largest cost this adds.
    """

    def __init__(self, *, url, model, prompt, timeout=30.0, send_prompt=True,
                 attempts=3, retry_delay=2.0):
        self._url = url.rstrip("/")
        self._model = model
        self._prompt = prompt
        self._timeout = float(timeout)
        self._send_prompt = bool(send_prompt)
        self._attempts = max(1, int(attempts))
        self._retry_delay = float(retry_delay)
        self._cache = {}
        self._lock = threading.Lock()
        self.answered = 0
        self.failed = 0          # individual requests that did not produce a verdict
        self.undecided = 0       # NAMES given up on after every attempt failed
        self.cached = 0
        self.last_error = None

    # ------------------------------------------------------------------ the port
    def judge(self, name):
        """True to crawl, False to skip, None for no opinion. Never raises."""
        text = _tidy(name)
        if not text:
            # No name is not evidence of anything. Saying "skip" here would silently drop
            # every channel whose title has not been read yet.
            return None

        with self._lock:
            if text in self._cache:
                self.cached += 1
                return self._cache[text]

        verdict = self._ask_with_retries(text)

        with self._lock:
            # A failure is not cached: the service may be back on the next call, and a cached
            # None would keep the gate degraded long after the model returned.
            if verdict is not None:
                self._cache[text] = verdict
        return verdict

    def _ask_with_retries(self, text):
        """Ask until it answers or the attempts run out.

        Worth doing now that nothing catches a failure: with the keyword list gone, one
        unanswered call is one channel not crawled. The usual causes are transient and local —
        a model still loading, or a request arriving while another is mid-generation — so a
        second attempt two seconds later usually lands.
        """
        for attempt in range(self._attempts):
            verdict = self._ask(text)
            if verdict is not None:
                return verdict
            if attempt + 1 < self._attempts:
                time.sleep(self._retry_delay)
        with self._lock:
            self.undecided += 1
            undecided = self.undecided
        # Loud, every time. With no keyword list behind this, an unanswered name is a channel
        # the crawl will not follow, and a run of them is the crawl quietly ceasing to expand.
        print(f"[name-gate] UNDECIDED after {self._attempts} attempts, skipping "
              f"{text[:60]!r} ({undecided} so far): {self.last_error}")
        return None

    # -------------------------------------------------------------- the plumbing
    def _ask(self, text):
        messages = []
        if self._send_prompt and self._prompt:
            messages.append({"role": "system", "content": self._prompt})
        messages.append({"role": "user", "content": text})
        body = json.dumps({
            "model": self._model,
            "messages": messages,
            "temperature": 0,
            "max_tokens": MAX_ANSWER_TOKENS,
            # Not optional -- see the module docstring. A reasoning model spends the whole
            # answer budget thinking and returns an empty string.
            "reasoning_effort": "none",
            "stream": False,
        }).encode("utf-8")

        request = urllib.request.Request(
            f"{self._url}/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                payload = json.load(response)
            answer = (payload["choices"][0]["message"].get("content") or "")
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as exc:
            return self._gave_up(f"{type(exc).__name__}: {exc}")

        verdict = read_verdict(answer)
        if verdict is None:
            # The model answered something that is not a verdict. Worth reporting with the
            # text, because it usually means the prompt or the model changed underneath.
            return self._gave_up(f"unreadable answer {answer.strip()[:60]!r}")
        with self._lock:
            self.answered += 1
        return verdict

    def _gave_up(self, why):
        with self._lock:
            self.failed += 1
            failed = self.failed
            self.last_error = why
        if failed == 1 or failed % FAILURE_REPORT_EVERY == 0:
            print(f"[name-gate] request failed ({failed} so far), retrying: {why}")
        return None

    def stats(self):
        """What the gate did, for a worker to print. Silence is what this exists against."""
        with self._lock:
            return {"answered": self.answered, "failed": self.failed, "cached": self.cached,
                    "undecided": self.undecided, "known": len(self._cache),
                    "last_error": self.last_error}


def read_verdict(answer):
    """Parse a model reply into True / False / None.

    Anchored at the start rather than searched, because the prompt's own text contains both
    words: a model that echoes an instruction would otherwise be read as a verdict. A reply
    that is neither is `None`, never a guess — guessing here is how a gate silently changes
    what the crawl collects.
    """
    text = (answer or "").strip()
    if _YES.match(text):
        return True
    if _NO.match(text):
        return False
    return None


def _tidy(name):
    """One line, no runaway length. What reaches the model is what a person would read."""
    text = " ".join(str(name or "").split())
    return text[:MAX_NAME]
