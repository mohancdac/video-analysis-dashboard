"""One claimed queue row, as a value.

`claim_specific_task` and `claim_next_task` both answer with a five-tuple. Naming the fields
stops a dispatcher indexing into it, which is where a reordered column becomes a task run as
the wrong type against the wrong channel.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ClaimedTask:
    """A task this account now owns."""

    task_id: int
    task_type: str
    #: NULL until a resolve lands — an invite hash has no channel id when it is queued.
    channel_id: int = None
    target_identifier: str = None
    #: The tier that queued it. ANALYST_REQUEST > ADMIN_SEED > DISCOVERED, and it decays by
    #: hop, so what this task discovers inherits from it rather than restarting at the bottom.
    origin: int = None

    @classmethod
    def of(cls, row):
        """From the claim query's `(id, channel_id, target, type, origin)` row, or None."""
        if not row:
            return None
        task_id, channel_id, target_identifier, task_type, origin = row
        return cls(task_id=task_id, task_type=task_type, channel_id=channel_id,
                   target_identifier=target_identifier, origin=origin)
