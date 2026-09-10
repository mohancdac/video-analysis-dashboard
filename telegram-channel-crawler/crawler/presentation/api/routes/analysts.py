"""Analyst accounts and sister-project credentials. Admin-only, every one of them.

Two principals, two tables, deliberately not one: a service credential in
`registry.analysts` is one `role` typo away from a machine holding somebody's permissions.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from crawler.application import analyst_admin_use_case as analyst_admin, service_admin_use_case as service_admin, session_control_use_case as session_control
from crawler.application.analyst_admin_use_case import AnalystAdminError
from crawler.application.service_admin_use_case import ServiceAdminError
from crawler.domain.policy import service_tokens
from crawler.presentation.api import deps, security
from crawler.presentation.api.responses import iso

router = APIRouter(tags=["administration"])


class NewAnalyst(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    role: str = Field(default="analyst", max_length=16)
    display_name: str = Field(default="", max_length=128)
    email: str = Field(default="", max_length=254)


class RoleChange(BaseModel):
    role: str = Field(min_length=1, max_length=16)


class ActiveChange(BaseModel):
    is_active: bool


class NewService(BaseModel):
    name: str = Field(min_length=1, max_length=service_tokens.NAME_MAX)
    description: str = Field(default="", max_length=500)
    lifetime_days: int = Field(default=service_tokens.DEFAULT_LIFETIME_DAYS, ge=1, le=3650)


class RevokeService(BaseModel):
    reason: str = Field(default="", max_length=500)


def _analyst_row(row):
    """One analyst on the wire. Never a password hash, in any shape."""
    return {k: (iso(v) if hasattr(v, "isoformat") else v)
            for k, v in dict(row).items() if k != "password_hash"}


# ------------------------------------------------------------------------------ analysts
@router.get("/api/analysts")
async def listing(principal=Depends(security.actor)):
    with deps.registry() as (analysts, _audit):
        return {"analysts": [_analyst_row(r) for r in
                             analyst_admin.list_analysts(principal, analysts=analysts)]}


@router.post("/api/analysts")
async def create(body: NewAnalyst, principal=Depends(security.actor)):
    """Create an account and return its temporary password.

    **Shown once and never stored in readable form.** The holder must replace it before they
    get a session at all -- `/api/auth/login` refuses a temporary password rather than issuing
    a token that never has to change it.
    """
    try:
        with deps.registry() as (analysts, audit):
            analyst_id, temporary = analyst_admin.create_analyst(
                principal, body.username, body.role, analysts=analysts, audit=audit,
                display_name=body.display_name or None, email=body.email or None)
    except AnalystAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"analyst_id": analyst_id, "temporary_password": temporary,
            "must_change_password": True}


@router.post("/api/analysts/{analyst_id}/password-reset")
async def reset_password(analyst_id: int, principal=Depends(security.actor)):
    """Issue a new temporary password. Returned once; the audit row records that it happened."""
    try:
        with deps.registry() as (analysts, audit):
            temporary = analyst_admin.reset_password(principal, analyst_id,
                                                     analysts=analysts, audit=audit)
    except AnalystAdminError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"analyst_id": analyst_id, "temporary_password": temporary}


@router.post("/api/analysts/{analyst_id}/active")
async def set_active(analyst_id: int, body: ActiveChange, principal=Depends(security.actor)):
    """Activate or deactivate an account.

    Deactivating also ends every session the analyst holds. Without that the account is
    disabled and the person stays signed in, which is the gap `restore_session`'s re-read
    exists to close from the other side.
    """
    try:
        with deps.registry_with_sessions() as (analysts, sessions, audit):
            analyst_admin.set_active(principal, analyst_id, body.is_active,
                                     analysts=analysts, audit=audit)
            ended = 0 if body.is_active else session_control.revoke_all_sessions(
                principal, analyst_id, sessions=sessions, audit=audit,
                why="deactivated")
    except AnalystAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"analyst_id": analyst_id, "is_active": body.is_active, "sessions_ended": ended}


@router.post("/api/analysts/{analyst_id}/role")
async def set_role(analyst_id: int, body: RoleChange, principal=Depends(security.actor)):
    try:
        with deps.registry() as (analysts, audit):
            analyst_admin.set_role(principal, analyst_id, body.role,
                                   analysts=analysts, audit=audit)
    except AnalystAdminError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"analyst_id": analyst_id, "role": body.role}


@router.post("/api/analysts/{analyst_id}/unlock")
async def unlock(analyst_id: int, principal=Depends(security.actor)):
    """Clear a lockout after too many failed sign-ins."""
    try:
        with deps.registry() as (analysts, audit):
            analyst_admin.unlock(principal, analyst_id, analysts=analysts, audit=audit)
    except AnalystAdminError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return {"analyst_id": analyst_id, "unlocked": True}


@router.post("/api/analysts/{analyst_id}/sessions/revoke")
async def revoke_sessions(analyst_id: int, principal=Depends(security.actor)):
    """Sign an analyst out everywhere."""
    with deps.registry_with_sessions() as (_analysts, sessions, audit):
        ended = session_control.revoke_all_sessions(principal, analyst_id, sessions=sessions,
                                                    audit=audit)
    return {"analyst_id": analyst_id, "sessions_ended": ended}


# ------------------------------------------------------------------- sister-project credentials
@router.get("/api/services")
async def service_listing(principal=Depends(security.actor)):
    """Every credential ever issued, including revoked ones. No token material."""
    with deps.services() as (store, _audit):
        return {"services": [{k: (iso(v) if hasattr(v, "isoformat") else v)
                              for k, v in dict(r).items() if k != "token_hash"}
                             for r in service_admin.list_credentials(principal, services=store)]}


@router.post("/api/services")
async def issue_service(body: NewService, principal=Depends(security.actor)):
    """Issue a credential. **The token is returned once and never stored.**

    It is deliberately absent from the audit entry -- the same rule that keeps login codes,
    2FA passwords and `api_hash` out of every other one. What is recorded is that a credential
    was issued, to what name, and when it expires.
    """
    try:
        with deps.services() as (store, audit):
            row, token = service_admin.issue_credential(
                principal, body.name, services=store, now=datetime.now(), audit=audit,
                description=body.description or None, lifetime_days=body.lifetime_days)
    except ServiceAdminError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"name": row["name"], "token": token,
            "expires_at": iso(row.get("expires_at")),
            "note": "This token is shown once. It is not stored and cannot be shown again."}


@router.post("/api/services/{name}/revoke")
async def revoke_service(name: str, body: RevokeService, principal=Depends(security.actor)):
    with deps.services() as (store, audit):
        done = service_admin.revoke_credential(principal, name, services=store, audit=audit,
                                               reason=body.reason or None)
    return {"name": name, "revoked": bool(done),
            "note": "" if done else "Already revoked, or no such service."}
