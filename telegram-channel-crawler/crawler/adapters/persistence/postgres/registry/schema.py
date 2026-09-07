"""DDL for the `registry` schema.

Additive only: `CREATE SCHEMA IF NOT EXISTS`, `CREATE TABLE IF NOT EXISTS`, no ALTER and
no DROP of anything pre-existing. Safe to run repeatedly, and safe to run against a
database holding live crawl data — `registry` is its own schema and touches no run.
"""

DDL = """
CREATE SCHEMA IF NOT EXISTS registry;

-- Analysts: who may sign in. Passwords are scrypt-encoded by
-- crawler.domain.policy.credentials, which stores its parameters inside the hash string,
-- so there is no separate salt column and the cost can be raised without a migration.
CREATE TABLE IF NOT EXISTS registry.analysts (
    analyst_id           SERIAL PRIMARY KEY,
    username             TEXT NOT NULL UNIQUE,
    display_name         TEXT,
    email                TEXT,
    role                 TEXT NOT NULL DEFAULT 'analyst'
                              CHECK (role IN ('analyst', 'admin')),
    password_hash        TEXT NOT NULL,
    must_change_password BOOLEAN NOT NULL DEFAULT TRUE,
    is_active            BOOLEAN NOT NULL DEFAULT TRUE,
    failed_attempts      INT     NOT NULL DEFAULT 0,
    locked_until         TIMESTAMP,
    created_at           TIMESTAMP NOT NULL DEFAULT NOW(),
    created_by           TEXT,
    last_login_at        TIMESTAMP
);

-- The CHECK is defence in depth: the permission policy already fails closed on an
-- unrecognised role, but a hand-typed UPDATE should fail loudly rather than silently
-- leaving someone with no access and no explanation.

-- Audit log: who did what, when, and whether it was allowed.
CREATE TABLE IF NOT EXISTS registry.audit_log (
    event_id        BIGSERIAL PRIMARY KEY,
    analyst_id      INT REFERENCES registry.analysts(analyst_id) ON DELETE SET NULL,
    username        TEXT,
    action          TEXT NOT NULL,
    outcome         TEXT NOT NULL DEFAULT 'ok'
                         CHECK (outcome IN ('ok', 'denied', 'error')),
    run             TEXT,
    target_platform TEXT,
    target_key      TEXT,
    detail          JSONB,
    at              TIMESTAMP NOT NULL DEFAULT NOW()
);

-- `username` is denormalised on purpose: an audit trail whose rows become anonymous when
-- an account is removed is not an audit trail. The FK goes to NULL, the name remains.
-- `outcome` records refusals too — a rejected attempt at a destructive action is exactly
-- the event worth keeping.

CREATE INDEX IF NOT EXISTS audit_log_at_idx
    ON registry.audit_log (at DESC);
CREATE INDEX IF NOT EXISTS audit_log_analyst_at_idx
    ON registry.audit_log (analyst_id, at DESC);
CREATE INDEX IF NOT EXISTS audit_log_action_at_idx
    ON registry.audit_log (action, at DESC);

-- Sign-in sessions that outlive a websocket connection, so a browser refresh does not sign
-- an analyst out. Rules live in crawler.domain.policy.sessions.
CREATE TABLE IF NOT EXISTS registry.analyst_sessions (
    session_id   BIGSERIAL PRIMARY KEY,
    analyst_id   INT NOT NULL REFERENCES registry.analysts(analyst_id) ON DELETE CASCADE,
    token_hash   TEXT NOT NULL UNIQUE,
    created_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    last_seen_at TIMESTAMP NOT NULL DEFAULT NOW(),
    expires_at   TIMESTAMP NOT NULL,
    revoked_at   TIMESTAMP,
    revoked_why  TEXT,
    created_ip   TEXT,
    user_agent   TEXT
);

-- Only the SHA-256 of the token is stored, so a database leak yields no usable sessions.
-- The plaintext exists in one place: the analyst's cookie. See the policy module for why
-- this is hashed fast rather than stretched like a password.
--
-- ON DELETE CASCADE, unlike audit_log's SET NULL: an audit trail that loses its subject stops
-- being a trail, whereas a session belonging to a deleted account is simply garbage. (In
-- practice accounts are deactivated rather than deleted, and deactivation revokes instead.)

CREATE INDEX IF NOT EXISTS analyst_sessions_analyst_idx
    ON registry.analyst_sessions (analyst_id);
-- Partial: the lookup on every page load only ever asks about live sessions, and this keeps
-- the index off the expired rows that accumulate until they are purged.
CREATE INDEX IF NOT EXISTS analyst_sessions_live_idx
    ON registry.analyst_sessions (token_hash) WHERE revoked_at IS NULL;

-- Sister projects calling the API. A machine, not a person, and deliberately not a row in
-- registry.analysts: a service credential in the same table as a login is one `role` typo
-- away from a machine holding somebody's permissions. Rules live in
-- crawler.domain.policy.service_tokens.
CREATE TABLE IF NOT EXISTS registry.service_clients (
    service_id   SERIAL PRIMARY KEY,
    name         TEXT NOT NULL UNIQUE,
    description  TEXT,
    token_hash   TEXT NOT NULL UNIQUE,
    is_active    BOOLEAN NOT NULL DEFAULT TRUE,
    created_at   TIMESTAMP NOT NULL DEFAULT NOW(),
    created_by   TEXT NOT NULL,
    expires_at   TIMESTAMP,
    revoked_at   TIMESTAMP,
    revoked_by   TEXT,
    revoked_why  TEXT,
    last_seen_at TIMESTAMP,
    CONSTRAINT service_name_is_a_slug CHECK (name ~ '^[a-z0-9][a-z0-9-]*$')
);

-- `created_by` is NOT NULL: issuing a credential to a machine is a person's decision, and an
-- unattributable one is the thing an audit trail exists to prevent. Same reasoning as the
-- OCR desktop tokens.
--
-- The CHECK mirrors `service_tokens.normalize_name`. It exists so a hand-typed INSERT cannot
-- create a name holding a colon, which would make `svc:<name>` ambiguous in an audit row.
--
-- `expires_at` NULL means no expiry -- allowed, because an integration woken at 3am by a
-- credential that aged out is its own kind of incident. Revocation is the reliable stop.

CREATE INDEX IF NOT EXISTS service_clients_live_idx
    ON registry.service_clients (token_hash) WHERE revoked_at IS NULL;
"""


def ensure_schema(conn):
    """Create the registry schema and tables if they are not already there."""
    with conn.cursor() as cur:
        cur.execute(DDL)
