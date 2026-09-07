"""Password hashing and login-attempt rules.

Stdlib only (`hashlib.scrypt`, `hmac.compare_digest`, `secrets`), so this stays in the
domain layer and stays unit-testable with no database and no clock of its own — every
function that cares about time takes `now` as an argument.

**Stored format.** One self-describing string per password rather than the separate
`password_hash` / `password_salt` columns originally sketched:

    scrypt$16384$8$1$<salt-b64>$<derived-b64>

The parameters travel with the hash, which buys two things. Raising the scrypt cost later
does not invalidate existing passwords — `needs_rehash` spots the old ones and they are
upgraded on the owner's next successful login. And moving to argon2 (which would need a
third-party package, hence an adapter) is a new scheme prefix alongside this one rather
than a migration of every row at once.

If this is going on a network, note what it does *not* cover: hashing protects the stored
passwords if the database leaks. It does nothing about the password crossing the wire,
which is the reverse proxy's job.
"""

import base64
import hashlib
import hmac
import secrets
from datetime import timedelta

# ~32ms per hash on the current box: slow enough to make offline guessing expensive,
# fast enough that an interactive login feels instant. Raise N (not r or p) to increase
# cost later; existing hashes keep verifying and get upgraded via needs_rehash.
SCHEME = "scrypt"
SCRYPT_N = 16384          # CPU/memory cost, must be a power of two
SCRYPT_R = 8              # block size
SCRYPT_P = 1              # parallelisation
DERIVED_KEY_BYTES = 32
SALT_BYTES = 16
_MAXMEM = 64 * 1024 * 1024  # explicit: the OpenSSL default is too low for these params

# Login-attempt rules. Five attempts is enough for a mistyped password and a retry with
# caps lock off; fifteen minutes is long enough to make scripted guessing pointless
# without an analyst having to call someone to get back in.
MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 15 * 60

#: Six, because an analyst who cannot set a password does not get an account, and the
#: 12-character rule was turning onboarding into a support request. Any character counts —
#: this is deliberately *not* a numeric PIN. The two differ by about 56,000x, and only in the
#: case that matters: `MAX_FAILED_ATTEMPTS` plus `LOCKOUT_SECONDS` already make online guessing
#: hopeless at either length (5 tries per 15 minutes is ~480 a day against a million PINs), so
#: the whole question is what happens if the database leaks. At ~32ms per scrypt hash, six
#: digits is an afternoon's work on one desktop and six mixed characters is years.
MIN_PASSWORD_LENGTH = 6

#: Distinct characters required. Three rather than five: at six characters, demanding five
#: distinct ones rejects most things a person would actually choose and pushes them back to a
#: sticky note, which is the failure this whole relaxation exists to avoid. It still catches
#: `aaaaaa` and `121212`, which is what it is for.
MIN_DISTINCT_CHARACTERS = 3


def _b64(raw):
    return base64.b64encode(raw).decode("ascii")


def _unb64(text):
    return base64.b64decode(text.encode("ascii"))


def _derive(password, salt, n, r, p):
    return hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=n, r=r, p=p,
        dklen=DERIVED_KEY_BYTES,
        maxmem=_MAXMEM,
    )


def hash_password(password, *, salt=None, n=None, r=None, p=None):
    """Encode `password` for storage, generating a fresh random salt.

    `salt` and the cost parameters are injectable for tests and for any tool that needs to
    produce a hash at non-default cost. Production callers pass none of them: every
    password then gets its own salt from `secrets.token_bytes` and the current parameters,
    which is what `needs_rehash` compares against.
    """
    if not isinstance(password, str) or not password:
        raise ValueError("Password must be a non-empty string.")
    salt = salt if salt is not None else secrets.token_bytes(SALT_BYTES)
    n = SCRYPT_N if n is None else int(n)
    r = SCRYPT_R if r is None else int(r)
    p = SCRYPT_P if p is None else int(p)
    derived = _derive(password, salt, n, r, p)
    return f"{SCHEME}${n}${r}${p}${_b64(salt)}${_b64(derived)}"


def _parse(encoded):
    """Split a stored hash into (n, r, p, salt, derived), or None if unusable.

    Returns None rather than raising for anything malformed — a corrupted row must fail
    the login, not crash the login page.
    """
    if not isinstance(encoded, str):
        return None
    parts = encoded.split("$")
    if len(parts) != 6 or parts[0] != SCHEME:
        return None
    try:
        n, r, p = int(parts[1]), int(parts[2]), int(parts[3])
        return n, r, p, _unb64(parts[4]), _unb64(parts[5])
    except (ValueError, TypeError, base64.binascii.Error):
        return None


def verify_password(password, encoded):
    """Whether `password` matches the stored hash.

    Compared with `hmac.compare_digest` so the comparison takes the same time whatever
    the input, rather than returning early at the first differing byte.
    """
    if not isinstance(password, str) or not password:
        return False
    parsed = _parse(encoded)
    if parsed is None:
        return False
    n, r, p, salt, expected = parsed
    try:
        candidate = _derive(password, salt, n, r, p)
    except (ValueError, MemoryError):
        # Stored parameters we cannot honour (absurd N, or beyond maxmem). Refuse rather
        # than letting an unverifiable row through.
        return False
    return hmac.compare_digest(candidate, expected)


def needs_rehash(encoded):
    """Whether a stored hash was made with weaker parameters than we now use.

    Call after a successful login: that is the only moment the plaintext is available to
    re-derive with, so it is the only place an upgrade can happen.
    """
    parsed = _parse(encoded)
    if parsed is None:
        return True  # unparseable or an older scheme — replace it
    n, r, p, _, _ = parsed
    return (n, r, p) != (SCRYPT_N, SCRYPT_R, SCRYPT_P)


def generate_temporary_password(length=14):
    """A random password for a newly issued login, to be changed on first use.

    `token_urlsafe` rather than a readable passphrase: this is typed once, and the
    account carries `must_change_password` until it is replaced.
    """
    return secrets.token_urlsafe(length)[:length]


def validate_password(password):
    """Problems with a password an analyst chose, as a list of messages. Empty = fine.

    Deliberately short. Long composition rules push people toward `Password1!` and a
    sticky note; length is the property that actually matters.
    """
    problems = []
    if not isinstance(password, str) or not password.strip():
        return ["Password must not be empty."]
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"Must be at least {MIN_PASSWORD_LENGTH} characters.")
    if len(set(password)) < MIN_DISTINCT_CHARACTERS:
        problems.append(
            f"Must use at least {MIN_DISTINCT_CHARACTERS} different characters.")
    if password.strip().lower() in {
        "password", "password123", "changeme", "letmein",
        "crawler", "telegram", "admin", "analyst", "cdac",
    }:
        problems.append("That password is too easy to guess.")
    return problems


def is_locked_out(locked_until, now):
    """Whether an account is currently locked. Both arguments are datetimes (or None)."""
    return locked_until is not None and locked_until > now


def lockout_after_failure(failed_attempts, now):
    """New (failed_attempts, locked_until) after one more failed login.

    Returns the *next* state rather than mutating anything, so the repository does a plain
    UPDATE and the escalation rule stays here and testable.
    """
    attempts = max(0, int(failed_attempts or 0)) + 1
    if attempts >= MAX_FAILED_ATTEMPTS:
        return attempts, now + timedelta(seconds=LOCKOUT_SECONDS)
    return attempts, None


def remaining_attempts(failed_attempts):
    """Attempts left before lockout — so the login form can warn before it happens."""
    return max(0, MAX_FAILED_ATTEMPTS - max(0, int(failed_attempts or 0)))
