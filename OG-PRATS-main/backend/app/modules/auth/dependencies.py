"""FastAPI dependencies for authentication and role-based authorization.

Every protected route depends on `get_current_user` (or one of the
`require_*` wrappers below) — never on trusting a client-supplied role.
"""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.security.tokens import TokenError, decode_access_token
from app.database.session import get_database_session
from app.modules.auth import repository

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    id: str
    username: str
    full_name: str
    role: str  # "admin" | "analyst" | "m_admin"


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_database_session),
) -> CurrentUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Authentication required.", headers={"WWW-Authenticate": "Bearer"})

    try:
        payload = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc

    user = repository.get_user_by_id(session, UUID(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="This account is no longer active.")

    # Trust the DB's current role over the token's — a role change or
    # disable takes effect on the very next request, not just next login.
    role = repository.get_role(session, user.role_id)
    if role is None:
        raise HTTPException(status_code=500, detail="User has no valid role assigned.")

    return CurrentUser(
        id=str(user.id), username=user.username, full_name=user.full_name or user.username, role=role.code
    )


def require_roles(*allowed_roles: str):
    """Dependency factory: 403s unless the caller's role is in `allowed_roles`."""

    def _dependency(current_user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if current_user.role not in allowed_roles:
            raise HTTPException(status_code=403, detail="You do not have permission to perform this action.")
        return current_user

    return _dependency


require_admin = require_roles("admin")
require_any_role = require_roles("admin", "analyst")
# M-Admin can view (never modify) a small, explicit set of admin-facing
# screens -- Dashboard, Daily Reports, Sheet Export. This dependency is
# ONLY ever added to those specific endpoints; every other admin-only
# route keeps using require_admin, completely unaffected.
require_admin_or_m_admin = require_roles("admin", "m_admin")
