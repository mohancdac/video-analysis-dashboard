"""Access control for the public Report Intelligence API.

Deliberately defined INSIDE the Report Intelligence module rather than in
`app/modules/auth/dependencies.py`, so the shared RBAC implementation is
not modified at all. This only *composes* the existing `get_current_user`
dependency — it adds no new authentication mechanism.

Permission model
----------------
The existing RBAC is role-code based ("admin" / "analyst") and has no
scope system. Rather than introduce one (a large change to a protected
module), this grants the conceptual `report_intelligence:read` scope to a
fixed allow-list of role codes, including a new read-only consumer role
for external projects.

Every endpoint guarded by this is READ-ONLY. There is no write path in the
public API at all — no create, update, delete, re-ingest, or configuration
endpoint exists to be authorized, so a consumer holding this permission
cannot mutate Report Intelligence data even if their token is stolen.
"""

from __future__ import annotations

from fastapi import Depends, HTTPException

from app.modules.auth.dependencies import CurrentUser, get_current_user

# The conceptual scope name, surfaced in errors and documentation.
SCOPE_REPORT_INTELLIGENCE_READ = "report_intelligence:read"

# Role codes that hold the read scope. `report_consumer` is the new
# least-privilege role for external Telegram/Website/APK projects: it has
# no complaint, assignment, user-management or admin capability anywhere
# else in the system, because no other route grants access to that role.
ROLES_WITH_REPORT_INTELLIGENCE_READ = frozenset({"admin", "analyst", "report_consumer"})


def require_report_intelligence_read(
    current_user: CurrentUser = Depends(get_current_user),
) -> CurrentUser:
    """Authorize a caller for read-only Report Intelligence access."""

    if current_user.role not in ROLES_WITH_REPORT_INTELLIGENCE_READ:
        raise HTTPException(
            status_code=403,
            detail=f"This operation requires the '{SCOPE_REPORT_INTELLIGENCE_READ}' permission.",
        )
    return current_user
