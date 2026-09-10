"""Record what a code path asks the database to do, so a change can be proved rather than claimed.

CLAUDE.md requires a differential for any change to live logic: run old and new over the same
inputs and compare. Recording only call *names* is not enough — a write that moves position in
the sequence, or starts passing a different channel_id, records identically to one that did
not change. So this records **name, order and scrubbed arguments**, and the raw
`conn.cursor().execute()` traffic beside them.

Used two ways:

  - as a golden file (`tests/golden/*.json`), captured and asserted against afterwards;
  - live, inside one test, to compare two implementations in the same process.

`scrub` is the only interesting part. Object identity varies between runs — connections,
media stores, Telethon handles — so those become `<ClassName>`. Everything that carries
meaning (ids, text, SQL, dates, params) is kept verbatim, because those are what the diff
exists to catch.
"""

import datetime
import inspect
import json
import types
from contextlib import contextmanager

#: Values that survive a scrub unchanged. Anything else is either recursed into or
#: replaced by its type name.
_ATOMS = (str, int, float, bool, type(None))


def scrub(value, _depth=0):
    """A value reduced to what two runs may legitimately be compared on."""
    if isinstance(value, bool) or isinstance(value, _ATOMS):
        return value
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.isoformat()
    if _depth > 6:                       # deep structures are not what this compares
        return f"<{type(value).__name__}>"
    if isinstance(value, dict):
        return {str(k): scrub(v, _depth + 1) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    if isinstance(value, (list, tuple, set)):
        items = sorted(value, key=repr) if isinstance(value, set) else value
        return [scrub(v, _depth + 1) for v in items]
    return f"<{type(value).__name__}>"


class CallLog:
    """An ordered record of what a code path asked the database to do."""

    def __init__(self):
        self.calls = []

    def record(self, name, args=(), kwargs=None):
        self.calls.append({
            "call": name,
            "args": [scrub(a) for a in args],
            "kwargs": {k: scrub(v) for k, v in sorted((kwargs or {}).items())},
        })

    # ------------------------------------------------------------------ comparison
    @property
    def names(self):
        return [c["call"] for c in self.calls]

    def dump(self, path):
        with open(path, "w") as fh:
            json.dump(self.calls, fh, indent=2, sort_keys=False)
            fh.write("\n")

    @staticmethod
    def load(path):
        with open(path) as fh:
            return json.load(fh)

    def diff(self, expected):
        """Lines describing how this run differs from `expected`, or [] when identical.

        Positional rather than set-based on purpose: order is part of the behaviour. A write
        that moves after the commit that used to follow it is a real change, and a set
        comparison would call the two runs equal.
        """
        out = []
        for i in range(max(len(self.calls), len(expected))):
            got = self.calls[i] if i < len(self.calls) else None
            want = expected[i] if i < len(expected) else None
            if got == want:
                continue
            out.append(f"[{i}] expected {_brief(want)}\n     got      {_brief(got)}")
        return out


def _brief(call):
    if call is None:
        return "<nothing>"
    args = ", ".join(repr(a) for a in call["args"])
    kw = ", ".join(f"{k}={v!r}" for k, v in call["kwargs"].items())
    return f"{call['call']}({', '.join(p for p in (args, kw) if p)})"




class RecordingCursor:
    """Records raw SQL. `rows` decides what a query answers.

    `rows` is a callable taking the SQL string and returning one row, so a test states its
    fixture in one place instead of spreading it over a chain of if-branches.
    """

    def __init__(self, log, rows):
        self._log, self._rows, self._row = log, rows, None

    def execute(self, sql, args=None):
        self._log.record("SQL", (" ".join(sql.split()),), {"args": args})
        self._row = self._rows(sql)

    def fetchone(self):
        return self._row

    def fetchall(self):
        return [self._row] if self._row else []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RecordingConn:
    """A connection whose only job is to hand out RecordingCursors."""

    def __init__(self, log, rows=lambda sql: None):
        self._log, self._rows = log, rows
        self.autocommit = True

    def cursor(self, **kwargs):
        return RecordingCursor(self._log, self._rows)




@contextmanager
def recording_class(log, *classes, returns=None):
    """Record what a use case asks its repositories to do, for the length of the block.

    **The boundary the goldens settle at.** A repository method is the durable contract: "the
    use case asked for the observation to be recorded" stays true wherever the query lives, so
    a golden pinned here survives a query moving between modules.

    Pinning the module that holds the SQL instead is what does not survive — the moment a
    caller stops routing through it the recordings go silent, and a golden that records
    nothing still passes.

    `returns` maps `"ClassName.method"` (or a bare method name) to an answer, or to a callable
    invoked with the call's arguments. `self` is not recorded — a connection is not a decision.
    """
    originals = []
    answers = dict(returns or {})
    for cls in classes:
        for name in dir(cls):
            if name.startswith("_"):
                continue
            attr = inspect.getattr_static(cls, name)
            if not isinstance(attr, types.FunctionType):
                continue
            label = f"{cls.__name__}.{name}"
            originals.append((cls, name, attr))
            setattr(cls, name, _method_recorder(
                log, label, answers.get(label, answers.get(name))))
    try:
        yield log
    finally:
        for cls, name, attr in originals:
            setattr(cls, name, attr)


def _method_recorder(log, label, answer):
    def call(self, *args, **kwargs):
        log.record(label, args, kwargs)
        return answer(*args, **kwargs) if callable(answer) else answer
    call.__name__ = label.rsplit(".", 1)[-1]
    return call




def install_over(monkeypatch, target, recorder):
    """Route every public function on a module *or class* to `recorder`'s matching attribute.

    Keeps the recorder's own assertion API — the tests go on reading `.calls` and `.progress`.

    A class works because the replacement is a *bound* method of the recorder, which is not a
    descriptor: `instance.method(x)` calls `recorder.method(x)` and the instance is never
    passed. So a recorder for a repository declares the repository's own signature — no `conn`.

    **Only what the recorder actually provides is routed.** A recorder with `__getattr__`
    catches everything; one with a handful of explicit methods catches exactly those, and the
    rest of the module is left alone. Routing unconditionally raised `AttributeError` at patch
    time for the second kind, which is a failure in the harness rather than in the code under
    test. Anything unrouted still reaches the real implementation and fails loudly on the fake
    connection, so this hides nothing.
    """
    for name in _routable(target):
        replacement = getattr(recorder, name, None)
        if replacement is None:
            continue
        monkeypatch.setattr(target, name, replacement)


#: The public functions each module defines, captured the first time it is routed.
#:
#: Read from a snapshot rather than from the module's current attributes because **the second
#: call would otherwise do nothing at all.** After one install the attribute is a bound method
#: of the recorder, not a `FunctionType` declared by the target, so the type guard rejects it
#: and a second recorder installed over the first is silently ignored. Nothing failed; the test simply asserted against the wrong
#: fake. monkeypatch restores the module between tests, so the first capture in a process sees
#: it pristine.
_ROUTABLE = {}


def _routable(target):
    key = f"{getattr(target, '__module__', '')}.{target.__name__}"
    if key not in _ROUTABLE:
        _ROUTABLE[key] = tuple(
            name for name in dir(target)
            if not name.startswith("_")
            and isinstance(inspect.getattr_static(target, name, None), types.FunctionType))
    return _ROUTABLE[key]


def _self_check():
    """Harness self-checks. Run: python tests/differential.py"""
    _check_install_over_is_repeatable()
    _check_recording_class_restores()
    print("differential self-check ok")


def _check_recording_class_restores():
    """A recorded class must be exactly itself again afterwards.

    Class attributes are patched in place, not on an instance, so a leak here would follow
    every later test in the process and the failure would surface somewhere unrelated.
    """
    class Repo:
        def write(self, value):
            return f"real {value}"

    before = Repo.write
    log = CallLog()
    with recording_class(log, Repo, returns={"Repo.write": lambda value: "faked"}):
        assert Repo().write(7) == "faked"
        assert log.names == ["Repo.write"], log.names
        assert log.calls[0]["args"] == [7], log.calls
    assert Repo.write is before, "recording_class did not restore the class"
    assert Repo().write(7) == "real 7"


def _check_install_over_is_repeatable():
    """`install_over` must still route after a previous install."""
    import types as _t

    import _pytest.monkeypatch as _mp

    module = _t.ModuleType("fake_db")
    module.answer = lambda: "real"
    module.answer.__module__ = "fake_db"

    class Rec:
        def __init__(self, value):
            self.value = value

        def answer(self):
            return self.value

    patcher = _mp.MonkeyPatch()
    try:
        install_over(patcher, module, Rec("first"))
        assert module.answer() == "first", module.answer()
        install_over(patcher, module, Rec("second"))
        assert module.answer() == "second", (
            "a second install was ignored — the bug this snapshot exists to fix")
    finally:
        patcher.undo()
        _ROUTABLE.pop("fake_db", None)


if __name__ == "__main__":
    _self_check()
