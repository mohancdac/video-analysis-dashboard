"""
Account roster + in-UI Telegram login for the Control Center.

The Telethon login is a multi-step, stateful flow (send code -> sign in with code ->
maybe 2FA). The login spans several HTTP requests, so we keep a single
persistent asyncio event loop in a background thread and hold the connected login client
alive there between steps. UI code calls the plain sync functions below.
"""

import json
import asyncio
import threading
from pathlib import Path

from telethon import TelegramClient, errors

import config

#: The repository root. Three levels up from `crawler/adapters/telegram/` — the roster
#: and the Telethon `.session` files live there, and a wrong answer here means every
#: worker fails to authenticate rather than raising.
WORKSPACE_DIR = Path(__file__).resolve().parents[3]
ACCOUNTS_FILE = WORKSPACE_DIR / "accounts.json"

#: Where the Telethon `.session` files live. Each one is a live Telegram credential — anyone
#: holding it can act as that account — so the directory is ignored by git as a whole rather
#: than by a `*.session` pattern. A pattern matches a name at every depth; a directory is a
#: place, and `.gitignore` anchors it with a leading slash.
SESSIONS_DIR = WORKSPACE_DIR / "sessions"

# ----------------------------------------------------------------- background event loop
_loop = None
_loop_lock = threading.Lock()
_pending = {}  # session_name -> {"client": TelegramClient, "phone": str, "hash": str}


def _ensure_loop():
    global _loop
    with _loop_lock:
        if _loop is None:
            _loop = asyncio.new_event_loop()
            threading.Thread(target=_loop.run_forever, daemon=True).start()
    return _loop


def _run(coro, timeout=60):
    fut = asyncio.run_coroutine_threadsafe(coro, _ensure_loop())
    return fut.result(timeout=timeout)


def session_path(session_name):
    """Where Telethon should open this account's session, without the `.session` suffix.

    **The one definition.** Three callers used to build this themselves and one of them passed
    a bare name, which Telethon resolves against the working directory — so the file a worker
    opened depended on where it was launched from. A wrong path here does not raise: Telethon
    creates an empty session and asks for a login code that no background process can answer.
    """
    SESSIONS_DIR.mkdir(exist_ok=True)
    return str(SESSIONS_DIR / session_name)


#: The old private name, kept because this module's own callers use it.
_session_path = session_path


# ----------------------------------------------------------------- roster (accounts.json)
def load_accounts_raw():
    if ACCOUNTS_FILE.exists():
        try:
            with open(ACCOUNTS_FILE, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, list) else []
        except (ValueError, OSError):
            return []
    return []


def _save_accounts(accounts):
    with open(ACCOUNTS_FILE, "w", encoding="utf-8") as f:
        json.dump(accounts, f, indent=2)


def add_account(name, phone, session_name, api_id=None, api_hash=None, resolves_per_hour=None):
    """Adds/updates an account in the roster (deduped by session_name).

    api_id/api_hash are stored per-account for risk isolation; if omitted the account
    falls back to the shared .env credentials at use time (see get_credentials).

    resolves_per_hour is a per-account resolve cap (the flood-prone op) so each number can
    be paced to its own trust level; if omitted it falls back to the global
    config.RESOLVES_PER_HOUR (see get_rate_limit)."""
    name = (name or session_name).strip()
    phone = (phone or "").strip()
    session_name = (session_name or "").strip()
    if not session_name or not phone:
        return False, "Phone and session name are required."
    # Preserve any existing per-account fields not being overwritten this call.
    existing = next((a for a in load_accounts_raw() if a.get("session_name") == session_name), {})
    accounts = [a for a in load_accounts_raw() if a.get("session_name") != session_name]
    entry = {"name": name, "phone": phone, "session_name": session_name}
    if api_id and api_hash:
        try:
            entry["api_id"] = int(api_id)
            entry["api_hash"] = str(api_hash).strip()
        except (ValueError, TypeError):
            return False, "API ID must be a number."
    elif existing.get("api_id") and existing.get("api_hash"):
        entry["api_id"] = existing["api_id"]
        entry["api_hash"] = existing["api_hash"]
    rph = resolves_per_hour if resolves_per_hour is not None else existing.get("resolves_per_hour")
    if rph is not None:
        try:
            rph = int(rph)
            if rph >= 0:
                entry["resolves_per_hour"] = rph
        except (ValueError, TypeError):
            return False, "Resolves/hour must be a whole number."
    accounts.append(entry)
    _save_accounts(accounts)
    return True, f"Account '{name}' saved."


def get_rate_limit(session_name):
    """Returns this account's per-hour resolve cap — its own if set, else the global default.
    Used by the worker so each number is paced to its own trust level."""
    for a in load_accounts_raw():
        if a.get("session_name") == session_name and a.get("resolves_per_hour") is not None:
            try:
                return int(a["resolves_per_hour"])
            except (ValueError, TypeError):
                break
    return config.RESOLVES_PER_HOUR


def set_rate_limit(session_name, resolves_per_hour):
    """Updates just the per-account resolve cap for an existing account."""
    accounts = load_accounts_raw()
    found = False
    for a in accounts:
        if a.get("session_name") == session_name:
            if resolves_per_hour is None or str(resolves_per_hour) == "":
                a.pop("resolves_per_hour", None)
            else:
                try:
                    a["resolves_per_hour"] = int(resolves_per_hour)
                except (ValueError, TypeError):
                    return False, "Resolves/hour must be a whole number."
            found = True
    if not found:
        return False, "Account not found."
    _save_accounts(accounts)
    return True, "Resolve cap updated."


def get_credentials(session_name):
    """Returns (api_id, api_hash) for an account — its own if set, else the .env default.
    Used by both the worker and the login flow so each number can be fully isolated."""
    for a in load_accounts_raw():
        if a.get("session_name") == session_name and a.get("api_id") and a.get("api_hash"):
            try:
                return int(a["api_id"]), str(a["api_hash"])
            except (ValueError, TypeError):
                break
    return config.API_ID, config.API_HASH


def remove_account(session_name, delete_session_file=False):
    """Removes an account from accounts.json; optionally deletes its .session file.

    Returns (False, ...) when this file held no such account. It used to return True either
    way, which read as success for a removal that did nothing: the Control Center lists the
    UNION of this file and the database, so an account the database knows and this file does
    not looked removable, reported "removed", and came straight back on the next load. See
    `telegram_accounts.remove_account`, which is what the consoles call.
    """
    before = load_accounts_raw()
    accounts = [a for a in before if a.get("session_name") != session_name]
    removed = len(accounts) < len(before)
    if removed:
        _save_accounts(accounts)
    if delete_session_file:
        for suffix in (".session", ".session-journal"):
            p = SESSIONS_DIR / f"{session_name}{suffix}"
            try:
                p.unlink()
            except OSError:
                pass
    if not removed:
        return False, (f"'{session_name}' is not in accounts.json, so nothing was removed "
                       f"from it.")
    return True, f"Account '{session_name}' removed."


# ----------------------------------------------------------------- login flow


def send_login_code(session_name, phone, api_id=None, api_hash=None):
    """Step 1: send the login code, using this number's own api_id/api_hash (its roster entry
    when the caller supplies none, and the .env default only when neither exists).
    Returns (status, message): 'already' | 'code_sent' | 'error'."""
    # The console cannot supply these: an api_hash is a credential and the accounts
    # endpoint deliberately does not serve one, so a re-login started from a page arrives
    # with neither. Falling through to the .env default would sign the session in under
    # the SHARED app rather than the one the number was registered with — and a flag on
    # that app then takes every account down together, which is the whole reason each
    # number has its own. get_credentials is the one definition of that chain.
    if not api_id and not api_hash:
        api_id, api_hash = get_credentials(session_name)
    api_id = int(api_id) if api_id else config.API_ID
    api_hash = (api_hash or config.API_HASH)
    if not api_id or not api_hash:
        return "error", "API ID / API Hash missing — enter them for this number, or set defaults in .env."

    async def _do():
        client = TelegramClient(_session_path(session_name), api_id, api_hash)
        await client.connect()
        if await client.is_user_authorized():
            me = await client.get_me()
            await client.disconnect()
            return "already", f"Already logged in as @{me.username or me.id}."
        sent = await client.send_code_request(phone)
        _pending[session_name] = {"client": client, "phone": phone, "hash": sent.phone_code_hash}
        return "code_sent", "Code sent — check your Telegram app (Settings > Devices / the Telegram service chat)."

    try:
        return _run(_do())
    except errors.FloodWaitError as exc:
        return "error", f"Flood wait: try again in {exc.seconds}s."
    except Exception as exc:
        return "error", f"Could not send code: {exc}"


def submit_login_code(session_name, code):
    """Step 2: sign in with the code. Returns (status, message).
    status: 'ok' | 'need_2fa' | 'error'."""
    st = _pending.get(session_name)
    if not st:
        return "error", "No pending login — send the code first."

    async def _do():
        client = st["client"]
        try:
            me = await client.sign_in(phone=st["phone"], code=str(code).strip(), phone_code_hash=st["hash"])
            await client.disconnect()
            _pending.pop(session_name, None)
            return "ok", f"Logged in as @{me.username or me.id}."
        except errors.SessionPasswordNeededError:
            return "need_2fa", "Two-factor password required."

    try:
        return _run(_do())
    except errors.PhoneCodeInvalidError:
        return "error", "Invalid code — check and re-enter."
    except errors.PhoneCodeExpiredError:
        _pending.pop(session_name, None)
        return "error", "Code expired — send a new one."
    except Exception as exc:
        return "error", f"Sign-in failed: {exc}"


def submit_2fa_password(session_name, password):
    """Step 3 (only if 2FA): complete login with the account password."""
    st = _pending.get(session_name)
    if not st:
        return "error", "No pending login — start over."

    async def _do():
        client = st["client"]
        me = await client.sign_in(password=password)
        await client.disconnect()
        _pending.pop(session_name, None)
        return "ok", f"Logged in as @{me.username or me.id}."

    try:
        return _run(_do())
    except errors.PasswordHashInvalidError:
        return "error", "Wrong 2FA password."
    except Exception as exc:
        return "error", f"2FA failed: {exc}"


def cancel_login(session_name):
    """Abort a pending login and disconnect its client."""
    st = _pending.pop(session_name, None)
    if st:
        try:
            _run(st["client"].disconnect())
        except Exception:
            pass
