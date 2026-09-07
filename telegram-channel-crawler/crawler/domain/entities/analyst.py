"""The Analyst: a person using the tool, and the actor every use case is performed by.

Deliberately holds no password material. Credential verification is an adapter concern
(scrypt hashing against `registry.analysts`); by the time an Analyst exists as a value
object, authentication has already happened and only *authorization* questions remain.
That split is what lets the permission rules be tested without touching a database.
"""

from dataclasses import dataclass
from enum import Enum


class Role(str, Enum):
    """What an analyst is allowed to be.

    Analysts investigate and file reports; admins additionally operate the crawler
    (accounts, workers, runs, tuning). Every analyst can *view* every run and every case —
    visibility is not restricted, only actions are.

    SERVICE is a sister project calling the API. It is a role in the permission table and
    nothing else: no analyst row, no password, no session.

    `str`-valued so a row read straight out of Postgres compares and serialises cleanly.
    """

    ANALYST = "analyst"
    ADMIN = "admin"
    #: A machine, not a person. Never stored in `registry.analysts` — see
    #: `crawler.domain.entities.service.ServiceClient` for why it is a separate principal.
    SERVICE = "service"

    @classmethod
    def parse(cls, value):
        """Role for a stored string, or None if it is not one we recognise.

        Returns None rather than raising so an unknown or corrupted role degrades to
        "no permissions" (see permissions.can) instead of crashing a request. A role that
        cannot be understood must never be treated as privileged.
        """
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value).strip().lower())
        except (ValueError, AttributeError):
            return None


@dataclass(frozen=True)
class Analyst:
    """An authenticated analyst.

    Frozen because an actor must not be mutated mid-request: a use case that could
    reassign `role` on the object it is checking would defeat the point of checking.
    """

    analyst_id: int
    username: str
    role: Role
    display_name: str = ""
    is_active: bool = True

    @property
    def label(self):
        """Name to show in the UI and to record in audit entries."""
        return self.display_name or self.username

    @property
    def is_admin(self):
        return self.role is Role.ADMIN
