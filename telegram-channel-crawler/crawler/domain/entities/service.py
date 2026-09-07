"""A sister project calling the API: an actor that is a machine, not a person.

Deliberately not an `Analyst` row. A service credential in the same table as a person's
login is one `role` typo away from a machine holding somebody's permissions, and an audit
row naming a service as though it were staff is worse than no row.
"""

from dataclasses import dataclass

from crawler.domain.entities.analyst import Role


@dataclass(frozen=True)
class ServiceClient:
    """An authenticated service. Quacks like an actor so `require()` needs no special case."""

    service_id: int
    name: str
    is_active: bool = True
    role: Role = Role.SERVICE

    @property
    def username(self):
        """What the audit log records. Prefixed so a service can never be read as a person,
        and so `svc:` can never collide with a username (`@` handles and logins have no colon)."""
        return f"svc:{self.name}"

    @property
    def analyst_id(self):
        """None: a service has no row in `registry.analysts`, and the audit FK must stay NULL."""
        return None

    @property
    def label(self):
        return self.username

    @property
    def is_admin(self):
        return False
