"""Managing the Telegram accounts the crawler uses.

Two things these tests care about beyond the usual guard checks:

1. **No credential reaches the audit log.** The login code, the 2FA password and the api_hash
   all pass through these use cases. An audit trail that records the secret defeats the
   point of having one.
2. **The per-account resolve cap is validated.** It is the main thing keeping a fresh number
   from being banned, and it was previously written to the roster file straight from a
   number_input with no check on what arrived.
"""

import dataclasses
import pathlib

import pytest

from crawler.application import telegram_accounts_use_case as tga
from crawler.application.telegram_accounts_use_case import TelegramAccountError
from crawler.domain.entities.analyst import Analyst, Role
from crawler.domain.policy.permissions import Action, NotAuthorized

ADMIN = Analyst(analyst_id=1, username="root", role=Role.ADMIN)
ANALYST = Analyst(analyst_id=2, username="a.sharma", role=Role.ANALYST)
SUSPENDED = dataclasses.replace(ADMIN, is_active=False)
REFUSED = [ANALYST, None, SUSPENDED]

SECRET_CODE = "54321"
SECRET_2FA = "correct-horse-battery"
SECRET_HASH = "0123456789abcdef0123456789abcdef"


class FakeAccountManager:
    """Stands in for account_manager. Connects to nothing."""

    def __init__(self, status="code_sent"):
        self.calls = []
        self.status = status
        self.rate_limits = {"crawler_session": 10}

    def send_login_code(self, session_name, phone, api_id=None, api_hash=None):
        self.calls.append(("send_login_code", session_name, phone, api_id, api_hash))
        return self.status, "code sent"

    #: What a sign-in reports. Overridden by the tests that need a failure.
    submit_result = None

    def submit_login_code(self, session_name, code):
        self.calls.append(("submit_login_code", session_name, code))
        return self.submit_result or ("ok", "signed in")

    def submit_2fa_password(self, session_name, password):
        self.calls.append(("submit_2fa", session_name, password))
        return "ok", "signed in"

    def cancel_login(self, session_name):
        self.calls.append(("cancel_login", session_name))

    def add_account(self, name, phone, session_name, api_id=None, api_hash=None,
                    resolves_per_hour=None):
        self.calls.append(("add_account", name, phone, session_name, api_id, api_hash,
                           resolves_per_hour))
        return True, f"saved {session_name}"

    #: What accounts.json reports back. Overridden by the tests that need the case the real
    #: file gives for an account it has never held.
    remove_result = None

    def remove_account(self, session_name, delete_session_file=False):
        self.calls.append(("remove_account", session_name, delete_session_file))
        return self.remove_result or (True, f"removed {session_name}")

    def get_rate_limit(self, session_name):
        return self.rate_limits.get(session_name, 10)

    def set_rate_limit(self, session_name, resolves_per_hour):
        self.calls.append(("set_rate_limit", session_name, resolves_per_hour))
        return True, "cap updated"


class FakeAudit:
    def __init__(self):
        self.entries = []

    def record(self, actor, action, *, outcome="ok", run=None, target_platform=None,
               target_key=None, detail=None):
        self.entries.append({"action": action, "outcome": outcome,
                             "target_key": target_key, "detail": detail or {}})

    def dump(self):
        return repr(self.entries)


# --------------------------------------------------------------- no leaked secrets
def test_the_login_code_never_reaches_the_audit_log():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.complete_login(ADMIN, "crawler_session", SECRET_CODE, accounts=am, audit=audit)
    assert SECRET_CODE not in audit.dump()
    # but it did reach account_manager, which needs it
    assert ("submit_login_code", "crawler_session", SECRET_CODE) in am.calls


def test_the_two_factor_password_never_reaches_the_audit_log():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.complete_2fa(ADMIN, "crawler_session", SECRET_2FA, accounts=am, audit=audit)
    assert SECRET_2FA not in audit.dump()
    assert ("submit_2fa", "crawler_session", SECRET_2FA) in am.calls


def test_the_api_hash_never_reaches_the_audit_log():
    """Only *whether* the account has its own credentials is worth recording."""
    am, audit = FakeAccountManager(), FakeAudit()
    tga.save_account(ADMIN, "n1", "+91", "sess", accounts=am, api_id=1234,
                     api_hash=SECRET_HASH, audit=audit)
    assert SECRET_HASH not in audit.dump()
    assert audit.entries[0]["detail"]["own_api_credentials"] is True


def test_a_missing_api_hash_is_recorded_as_using_the_shared_default():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.save_account(ADMIN, "n1", "+91", "sess", accounts=am, audit=audit)
    assert audit.entries[0]["detail"]["own_api_credentials"] is False


def test_the_login_code_is_not_leaked_via_send_login_code_either():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.begin_login(ADMIN, "sess", "+919876543210", accounts=am,
                    api_id=1234, api_hash=SECRET_HASH, audit=audit)
    assert SECRET_HASH not in audit.dump()


# ------------------------------------------------------------------- the login flow
def test_admin_can_send_a_login_code():
    am, audit = FakeAccountManager(), FakeAudit()
    status, _ = tga.begin_login(ADMIN, "sess", "+91", accounts=am, audit=audit)
    assert status == "code_sent"
    assert audit.entries[0]["action"] is Action.TELEGRAM_ACCOUNT_MANAGE
    assert audit.entries[0]["outcome"] == "ok"


def test_a_failed_send_is_audited_as_an_error():
    am, audit = FakeAccountManager(status="error"), FakeAudit()
    tga.begin_login(ADMIN, "sess", "+91", accounts=am, audit=audit)
    assert audit.entries[0]["outcome"] == "error"


@pytest.mark.parametrize("session_name,phone", [("", "+91"), ("sess", ""), ("", "")])
def test_a_login_without_both_a_session_and_a_phone_is_refused(session_name, phone):
    """send_login_code is itself rate-limited; a doomed attempt still costs the number."""
    am = FakeAccountManager()
    with pytest.raises(TelegramAccountError):
        tga.begin_login(ADMIN, session_name, phone, accounts=am)
    assert am.calls == []


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_an_empty_login_code_is_refused_before_the_api_call(blank):
    am = FakeAccountManager()
    with pytest.raises(TelegramAccountError):
        tga.complete_login(ADMIN, "sess", blank, accounts=am)
    assert am.calls == []


def test_an_empty_2fa_password_is_refused():
    am = FakeAccountManager()
    with pytest.raises(TelegramAccountError):
        tga.complete_2fa(ADMIN, "sess", "", accounts=am)
    assert am.calls == []


def test_cancelling_a_login_disconnects_the_client():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.cancel_login(ADMIN, "sess", accounts=am, audit=audit)
    assert ("cancel_login", "sess") in am.calls
    assert audit.entries[0]["detail"]["operation"] == "cancel_login"


# --------------------------------------------------------------------- rate limits
def test_an_out_of_range_resolve_cap_is_clamped_before_it_reaches_the_roster():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.set_rate_limit(ADMIN, "crawler_session", 99999, accounts=am, audit=audit)
    assert ("set_rate_limit", "crawler_session", 500) in am.calls
    assert audit.entries[0]["detail"]["to"] == 500


def test_a_zero_resolve_cap_is_raised_to_the_minimum():
    am = FakeAccountManager()
    tga.set_rate_limit(ADMIN, "crawler_session", 0, accounts=am)
    assert ("set_rate_limit", "crawler_session", 1) in am.calls


def test_the_previous_cap_is_recorded_alongside_the_new_one():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.set_rate_limit(ADMIN, "crawler_session", 50, accounts=am, audit=audit)
    detail = audit.entries[0]["detail"]
    assert detail["from"] == 10 and detail["to"] == 50


def test_clearing_the_cap_passes_none_through():
    """None means 'fall back to the global default', which is a real choice."""
    am = FakeAccountManager()
    tga.set_rate_limit(ADMIN, "crawler_session", "", accounts=am)
    assert ("set_rate_limit", "crawler_session", None) in am.calls


def test_a_non_numeric_cap_is_refused_with_a_usable_message():
    am = FakeAccountManager()
    with pytest.raises(TelegramAccountError, match="whole number"):
        tga.set_rate_limit(ADMIN, "crawler_session", "lots", accounts=am)
    assert am.calls == []


def test_save_account_also_clamps_its_resolve_cap():
    am = FakeAccountManager()
    tga.save_account(ADMIN, "n", "+91", "sess", accounts=am, resolves_per_hour=99999)
    assert am.calls[0][-1] == 500


# ---------------------------------------------------------------------- removal
def test_removing_an_account_records_whether_the_session_file_went_too():
    """Deleting the session file means the next login needs a code sent to the phone."""
    am, audit = FakeAccountManager(), FakeAudit()
    tga.remove_account(ADMIN, "sess", accounts=am, delete_session_file=True, audit=audit)
    assert ("remove_account", "sess", True) in am.calls
    assert audit.entries[0]["detail"]["session_file_deleted"] is True


def test_removing_without_deleting_the_session_file_is_the_default():
    am, audit = FakeAccountManager(), FakeAudit()
    tga.remove_account(ADMIN, "sess", accounts=am, audit=audit)
    assert ("remove_account", "sess", False) in am.calls


# -------------------------------------------------------------------------- refusals
@pytest.mark.parametrize("actor", REFUSED)
@pytest.mark.parametrize("operation", [
    lambda actor, am: tga.begin_login(actor, "sess", "+91", accounts=am),
    lambda actor, am: tga.complete_login(actor, "sess", "12345", accounts=am),
    lambda actor, am: tga.complete_2fa(actor, "sess", "pw", accounts=am),
    lambda actor, am: tga.cancel_login(actor, "sess", accounts=am),
    lambda actor, am: tga.save_account(actor, "n", "+91", "sess", accounts=am),
    lambda actor, am: tga.remove_account(actor, "sess", accounts=am),
    lambda actor, am: tga.set_rate_limit(actor, "sess", 50, accounts=am),
])
def test_a_non_admin_cannot_touch_telegram_accounts(actor, operation):
    am = FakeAccountManager()
    with pytest.raises(NotAuthorized):
        operation(actor, am)
    assert am.calls == [], "the refusal must fire before account_manager is reached"


def test_permission_is_checked_before_the_arguments_are_validated():
    """An analyst gets 'not permitted', not 'enter a code' — the latter implies the
    operation would otherwise have been allowed."""
    am = FakeAccountManager()
    with pytest.raises(NotAuthorized):
        tga.complete_login(ANALYST, "sess", "", accounts=am)
    assert am.calls == []


# ------------------------------------------------------------------ audit optional
def test_everything_works_without_an_audit_log():
    am = FakeAccountManager()
    assert tga.begin_login(ADMIN, "sess", "+91", accounts=am)[0] == "code_sent"
    assert tga.complete_login(ADMIN, "sess", "1", accounts=am)[0] == "ok"
    assert tga.save_account(ADMIN, "n", "+91", "sess", accounts=am)[0] is True
    assert tga.remove_account(ADMIN, "sess", accounts=am)[0] is True


# --------------------------------------------------- the credentials a re-login signs in with
def test_a_relogin_uses_the_account_s_own_credentials_not_the_shared_ones(tmp_path,
                                                                          monkeypatch):
    """A login started from the console arrives with no api_id and no api_hash.

    It has to: an `api_hash` is a credential, and `/api/telegram-accounts` deliberately does
    not serve one, so the browser has nothing to send back. Falling through to the `.env`
    default would sign the session in under the **shared** app rather than the one the number
    was registered with — and a flag against that app takes every account down together,
    which is the whole reason each number carries its own.
    """
    from crawler.adapters.telegram import account_manager

    monkeypatch.setattr(account_manager, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    account_manager._save_accounts([
        {"name": "two", "phone": "+911", "session_name": "s2",
         "api_id": 4242, "api_hash": "its-own-hash"},
    ])

    used = {}

    def capture(session_path, api_id, api_hash):
        used["api_id"], used["api_hash"] = api_id, api_hash
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(account_manager, "TelegramClient", capture)
    status, _message = account_manager.send_login_code("s2", "+911")

    assert status == "error"          # the fake client refuses to connect, which is the point
    assert used == {"api_id": 4242, "api_hash": "its-own-hash"}


def test_a_number_with_no_roster_entry_still_falls_back_to_the_shared_credentials(
        tmp_path, monkeypatch):
    """The add-account case: nothing is on the roster yet, so `.env` is the only answer."""
    import config

    from crawler.adapters.telegram import account_manager

    monkeypatch.setattr(account_manager, "ACCOUNTS_FILE", tmp_path / "empty.json")
    monkeypatch.setattr(config, "API_ID", 111)
    monkeypatch.setattr(config, "API_HASH", "shared")

    used = {}

    def capture(session_path, api_id, api_hash):
        used["api_id"], used["api_hash"] = api_id, api_hash
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(account_manager, "TelegramClient", capture)
    account_manager.send_login_code("brand-new", "+919")

    assert used == {"api_id": 111, "api_hash": "shared"}


def test_credentials_the_caller_supplies_win_over_the_roster(tmp_path, monkeypatch):
    """Adding a number re-registers it: what was just typed must beat what is on file."""
    from crawler.adapters.telegram import account_manager

    monkeypatch.setattr(account_manager, "ACCOUNTS_FILE", tmp_path / "accounts.json")
    account_manager._save_accounts([
        {"name": "two", "phone": "+911", "session_name": "s2",
         "api_id": 4242, "api_hash": "stale"},
    ])

    used = {}

    def capture(session_path, api_id, api_hash):
        used["api_id"], used["api_hash"] = api_id, api_hash
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(account_manager, "TelegramClient", capture)
    account_manager.send_login_code("s2", "+911", api_id=99, api_hash="just-typed")

    assert used == {"api_id": 99, "api_hash": "just-typed"}


# ------------------------------------------------- removal has to reach BOTH rosters
class FakeCrawlerAccounts:
    """The database side. Hides and restores; deliberately offers no delete."""

    def __init__(self, known=(), hidden=()):
        self._known = set(known)
        self.hidden_now = set(hidden)
        self.calls = []

    def knows(self, session_file):
        self.calls.append(("knows", session_file))
        return session_file in self._known

    def hide(self, session_file):
        self.calls.append(("hide", session_file))
        if session_file not in self._known or session_file in self.hidden_now:
            return False
        self.hidden_now.add(session_file)
        return True

    def restore(self, session_file):
        self.calls.append(("restore", session_file))
        if session_file not in self.hidden_now:
            return False
        self.hidden_now.discard(session_file)
        return True


def test_an_account_only_the_database_knows_is_still_removed():
    """The failure this fixes, exactly.

    The Control Center lists the union of accounts.json and the database. Removal edited the
    file alone, so for the one account the database knew and the file did not it changed
    nothing, said "removed", and let the row come back on the next load. That account was
    `vedant_session` — the one somebody actually wanted gone.
    """
    accounts = FakeAccountManager()
    accounts.remove_result = (False, "not in accounts.json")
    crawler = FakeCrawlerAccounts(known={"vedant_session"})

    ok, message = tga.remove_account(
        ADMIN, "vedant_session", accounts=accounts, crawler_accounts=crawler)

    assert ok is True
    assert "hidden in the database" in message
    assert "vedant_session" in crawler.hidden_now


def test_removing_never_deletes_anything():
    """The row owns the account's channel_access, and an access_hash is per account: of the
    1,777 channels `vedant_session` can address, 1,622 are addressable by no other account.
    A delete is unrecoverable short of re-resolving every one from a live session, so removal
    hides and the data stays."""
    crawler = FakeCrawlerAccounts(known={"vedant_session"})
    tga.remove_account(ADMIN, "vedant_session", accounts=FakeAccountManager(),
                       crawler_accounts=crawler)
    assert not any(call[0] in ("delete", "purge", "drop") for call in crawler.calls), crawler.calls


def test_a_removal_that_changed_nothing_does_not_report_success():
    """A no-op reported as success is what sent somebody back to press the button again."""
    accounts = FakeAccountManager()
    accounts.remove_result = (False, "not in accounts.json")
    crawler = FakeCrawlerAccounts(known=set())

    ok, message = tga.remove_account(
        ADMIN, "never-heard-of-it", accounts=accounts, crawler_accounts=crawler)

    assert ok is False
    assert "not in accounts.json" in message


def test_the_audit_records_which_side_actually_changed():
    """"Removed" alone hides a half that did nothing, which is how this went unnoticed."""
    audit = FakeAudit()
    accounts = FakeAccountManager()
    accounts.remove_result = (False, "not in accounts.json")
    tga.remove_account(ADMIN, "vedant_session", accounts=accounts,
                       crawler_accounts=FakeCrawlerAccounts(known={"vedant_session"}),
                       audit=audit)
    detail = audit.entries[-1]["detail"]
    assert detail["removed_from_roster_file"] is False
    assert detail["hidden_in_database"] is True


def test_an_account_can_be_put_back():
    crawler = FakeCrawlerAccounts(known={"vedant_session"}, hidden={"vedant_session"})
    assert tga.restore_account(ADMIN, "vedant_session", crawler_accounts=crawler) is True
    assert crawler.hidden_now == set()


def test_restoring_an_account_the_database_does_not_know_is_refused():
    with pytest.raises(TelegramAccountError):
        tga.restore_account(ADMIN, "ghost", crawler_accounts=FakeCrawlerAccounts())


@pytest.mark.parametrize("actor", [ANALYST, None])
def test_a_non_admin_cannot_restore_an_account(actor):
    crawler = FakeCrawlerAccounts(known={"vedant_session"}, hidden={"vedant_session"})
    with pytest.raises(NotAuthorized):
        tga.restore_account(actor, "vedant_session", crawler_accounts=crawler)
    assert crawler.calls == []


# --------------------------------------------- signing in is the undo, without a button
def test_a_successful_sign_in_puts_a_removed_account_back():
    """The property that makes removing safe to do on a hunch.

    Signing the account in is what somebody does anyway to start using it again, so the undo
    needs nobody to know a button exists.
    """
    crawler = FakeCrawlerAccounts(known={"s1"}, hidden={"s1"})
    accounts = FakeAccountManager()
    accounts.submit_result = ("ok", "signed in")
    tga.complete_login(ADMIN, "s1", "12345", accounts=accounts, crawler_accounts=crawler)
    assert crawler.hidden_now == set()


def test_a_two_factor_sign_in_puts_it_back_too():
    """The 2FA branch is a separate return path and was the one likely to be forgotten."""
    crawler = FakeCrawlerAccounts(known={"s1"}, hidden={"s1"})
    tga.complete_2fa(ADMIN, "s1", "hunter2", accounts=FakeAccountManager(),
                     crawler_accounts=crawler)
    assert crawler.hidden_now == set()


def test_an_already_signed_in_account_is_put_back_when_a_login_is_started():
    """`already` means the session was valid the whole time, so there was never anything to
    hide it for."""
    crawler = FakeCrawlerAccounts(known={"s1"}, hidden={"s1"})
    tga.begin_login(ADMIN, "s1", "+911", accounts=FakeAccountManager(status="already"),
                    crawler_accounts=crawler)
    assert crawler.hidden_now == set()


def test_a_failed_sign_in_leaves_a_removed_account_removed():
    """Only success is the undo. A wrong code must not resurrect the row."""
    crawler = FakeCrawlerAccounts(known={"s1"}, hidden={"s1"})
    accounts = FakeAccountManager()
    accounts.submit_result = ("error", "wrong code")
    tga.complete_login(ADMIN, "s1", "00000", accounts=accounts, crawler_accounts=crawler)
    assert crawler.hidden_now == {"s1"}


def test_a_sign_in_still_succeeds_when_the_flag_cannot_be_cleared():
    """The session file is written by then either way. Reporting a successful sign-in as a
    failure because of bookkeeping would send somebody through the whole flow again — and
    `send_login_code` is rate-limited, so a repeat costs the number a flood wait."""
    class Broken(FakeCrawlerAccounts):
        def restore(self, session_file):
            raise RuntimeError("database is away")

    status, _message = tga.complete_login(ADMIN, "s1", "12345",
                                          accounts=FakeAccountManager(),
                                          crawler_accounts=Broken(known={"s1"}))
    assert status == "ok"


def test_an_inactive_account_claims_nothing():
    """`is_active` has to bind where the work is handed out, not only where it is offered.

    Until this clause existed nothing enforced it. The Control Center offered to remove an
    account and the pin picker stopped listing it, while a worker already running for that
    account went on claiming tasks exactly as before — so the control said the account was
    stopped and the crawl carried on using it.

    A source check rather than a database one: the failure is a missing WHERE clause, and a
    fixture with no inactive account passes either way.
    """
    source = pathlib.Path(__file__).resolve().parents[1].joinpath(
        "crawler", "adapters", "persistence", "postgres", "crawl_task_repository.py").read_text()
    start = source.index("def claim_next_task")
    account_check = source[source.index("WITH account_check AS (", start):
                           source.index("next_task AS (", start)]
    assert "is_active" in account_check, (
        "claim_next_task no longer excludes an inactive account, so removing an account "
        "stops nothing for a worker that is already up.")
    # Nullable with DEFAULT TRUE: a bare `AND is_active` would silence an account whose flag
    # was never written, which is the opposite mistake and just as quiet.
    assert "COALESCE(is_active, TRUE)" in account_check, account_check
