"""The login gate, driven through Streamlit's AppTest against a fake registry.

Covers the things that only show up when the form is actually rendered: that an
unauthenticated visitor sees nothing but the login form, that a temporary password blocks
the app until it is replaced, and that a registry which cannot be reached says so instead
of looking like a wrong password.

The rules themselves (who may do what, lockout arithmetic) are covered directly in
tests/test_permissions.py and tests/test_credentials.py — driving a UI to reach a branch is
slower and only covers the paths a test happens to click.
"""

from contextlib import contextmanager
from pathlib import Path

from streamlit.testing.v1 import AppTest

from crawler.domain.entities.analyst import Role
from crawler.domain.policy import credentials as creds
from crawler.presentation.streamlit import login

HARNESS = str(Path(__file__).parent / "apps" / "login_harness.py")
GOOD = "kolkata-frontier-2026"


class FakeAnalysts:
    def __init__(self, **overrides):
        self.record = {
            "analyst_id": 3,
            "username": "a.sharma",
            "display_name": "A. Sharma",
            "role": Role.ANALYST.value,
            "password_hash": creds.hash_password(GOOD, n=1024),  # cheap for tests
            "must_change_password": False,
            "is_active": True,
            "failed_attempts": 0,
            "locked_until": None,
        }
        self.record.update(overrides)
        self.password_sets = []

    def credentials_for(self, username):
        if not username or username.lower() != self.record["username"]:
            return None
        return dict(self.record)

    def record_login_failure(self, analyst_id, failed_attempts, locked_until):
        self.record["failed_attempts"] = failed_attempts
        self.record["locked_until"] = locked_until

    def record_login_success(self, analyst_id, *, new_password_hash=None):
        self.record["failed_attempts"] = 0
        if new_password_hash:
            self.record["password_hash"] = new_password_hash

    def set_password(self, analyst_id, password_hash, *, must_change_password=False):
        self.record["password_hash"] = password_hash
        self.record["must_change_password"] = must_change_password
        self.password_sets.append(password_hash)


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, **kwargs):
        self.entries.append((getattr(actor, "username", None), action,
                             kwargs.get("outcome")))


def _install(monkeypatch, analysts, audit=None, *, raises=None):
    """Point login.registry_scope at fakes (or make it fail) for the duration of a test."""
    audit = audit if audit is not None else FakeAudit()

    @contextmanager
    def scope():
        if raises is not None:
            raise raises
        yield analysts, audit

    monkeypatch.setattr(login, "registry_scope", scope)
    return analysts, audit




def _run(monkeypatch, analysts, **kw):
    audit = _install(monkeypatch, analysts, **kw)[1]
    at = AppTest.from_file(HARNESS, default_timeout=30)
    at.run()
    return at, audit


def _body(at):
    return " ".join(m.value for m in at.markdown) + " " + \
           " ".join(getattr(t, "value", "") for t in at.title)


# ------------------------------------------------------------------ unauthenticated
def test_a_visitor_sees_only_the_login_form(monkeypatch):
    at, _ = _run(monkeypatch, FakeAnalysts())
    assert not at.exception
    assert len(at.text_input) == 2                    # username + password, nothing else
    assert "Signed in" not in _body(at)


def test_submitting_an_empty_form_complains_rather_than_signing_in(monkeypatch):
    at, _ = _run(monkeypatch, FakeAnalysts())
    at.button[0].click().run()
    assert "Enter a username and password" in " ".join(e.value for e in at.error)


# ------------------------------------------------------------------------- sign-in
def test_correct_credentials_reach_the_app(monkeypatch):
    at, audit = _run(monkeypatch, FakeAnalysts())
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    assert not at.exception
    body = _body(at)
    assert "actor:a.sharma" in body
    assert "role:analyst" in body
    assert ("a.sharma", "sign_in", "ok") in audit.entries


def test_the_session_starts_on_the_one_dataset(monkeypatch):
    """Was `run:freshrun`, from `active_run.txt`. That file could name a schema that had since
    been dropped, and a session pinned there read `public` while displaying the dead name."""
    at, _ = _run(monkeypatch, FakeAnalysts())
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()
    assert "run:default" in _body(at)


def test_a_wrong_password_keeps_the_form_and_audits_the_refusal(monkeypatch):
    at, audit = _run(monkeypatch, FakeAnalysts())
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value("wrong")
    at.button[0].click().run()

    assert "Incorrect username or password" in " ".join(e.value for e in at.error)
    assert "Signed in" not in _body(at)
    assert ("a.sharma", "sign_in", "denied") in audit.entries


def test_an_unknown_username_gives_the_same_message_as_a_wrong_password(monkeypatch):
    at, _ = _run(monkeypatch, FakeAnalysts())
    at.text_input[0].set_value("nobody")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()
    assert "Incorrect username or password" in " ".join(e.value for e in at.error)


def test_a_near_lockout_warns_before_it_happens(monkeypatch):
    at, _ = _run(monkeypatch,
                 FakeAnalysts(failed_attempts=creds.MAX_FAILED_ATTEMPTS - 2))
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value("wrong")
    at.button[0].click().run()
    assert any("attempt(s) left" in w.value for w in at.warning)


def test_a_deactivated_account_is_told_so(monkeypatch):
    at, _ = _run(monkeypatch, FakeAnalysts(is_active=False))
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()
    assert "deactivated" in " ".join(e.value for e in at.error)


# --------------------------------------------------- temporary password enforcement
def test_a_temporary_password_blocks_the_app_until_it_is_replaced(monkeypatch):
    analysts = FakeAnalysts(must_change_password=True)
    at, _ = _run(monkeypatch, analysts)
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    body = _body(at)
    assert "Choose a new password" in body
    assert "Signed in" not in body, "the app must not be reachable on a temporary password"


def test_changing_the_temporary_password_lets_the_analyst_through(monkeypatch):
    analysts = FakeAnalysts(must_change_password=True)
    at, _ = _run(monkeypatch, analysts)
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    at.text_input[0].set_value(GOOD)                      # current
    at.text_input[1].set_value("brand-new-passphrase")    # new
    at.text_input[2].set_value("brand-new-passphrase")    # confirm
    at.button[0].click().run()

    assert not at.exception
    assert analysts.password_sets, "the new password should have been stored"
    assert creds.verify_password("brand-new-passphrase", analysts.password_sets[-1])
    assert "actor:a.sharma" in _body(at)


def test_mismatched_confirmation_is_rejected_without_writing(monkeypatch):
    analysts = FakeAnalysts(must_change_password=True)
    at, _ = _run(monkeypatch, analysts)
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    at.text_input[0].set_value(GOOD)
    at.text_input[1].set_value("brand-new-passphrase")
    at.text_input[2].set_value("a-different-passphrase")
    at.button[0].click().run()

    assert "do not match" in " ".join(e.value for e in at.error)
    assert analysts.password_sets == []


def test_a_weak_replacement_is_rejected_without_writing(monkeypatch):
    analysts = FakeAnalysts(must_change_password=True)
    at, _ = _run(monkeypatch, analysts)
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    at.text_input[0].set_value(GOOD)
    at.text_input[1].set_value("short")
    at.text_input[2].set_value("short")
    at.button[0].click().run()

    # Read from the policy rather than spelling the number: this assertion is about the
    # refusal reaching the form, not about what the minimum currently is, and a hardcoded
    # figure makes an unrelated policy change look like a login-gate regression.
    assert f"{creds.MIN_PASSWORD_LENGTH} characters" in " ".join(e.value for e in at.error)
    assert analysts.password_sets == []


# ------------------------------------------------------------------ registry failure
def test_an_unreachable_registry_says_so_instead_of_looking_like_a_bad_password(monkeypatch):
    at, _ = _run(monkeypatch, FakeAnalysts(),
                 raises=RuntimeError('relation "registry.analysts" does not exist'))
    at.text_input[0].set_value("a.sharma")
    at.text_input[1].set_value(GOOD)
    at.button[0].click().run()

    errors = " ".join(e.value for e in at.error)
    assert "Could not reach the analyst registry" in errors
    assert "Incorrect username or password" not in errors
    assert any("bootstrap_admin" in c.value for c in at.caption)
