"""Domain operations on discovered links and their sub-work-items.

Investigation pipeline, Phase 1: the minimal layer over the EXISTING
tables. There is no new table for any of this:

    discovered link   telegram_evidence_urls
    parent Work Item  investigation_targets (discovered_from_target_id IS NULL)
    sub Work Item     investigation_targets (discovered_from_target_id = parent)
    canonical target  indicators

What this module deliberately does NOT do (later phases): extract URLs,
classify them, dispatch anything, call any external service, or compose
reports. It only records and relates what a later phase decides.

The project links rows by foreign-key column and explicit query -- no
model uses ORM relationship() -- so neither does this.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.investigation_target import InvestigationTarget
from app.models.telegram_evidence_url import ALL_CLASSIFICATIONS, TelegramEvidenceUrl


class DiscoveredLinkError(ValueError):
    """A discovered-link operation that would break the domain model."""


def links_for_parent(
    session: Session, parent_work_item_id: UUID, *, eligible: bool | None = None,
) -> list[TelegramEvidenceUrl]:
    """Every link discovered under one parent Work Item -- eligible AND
    filtered alike. Filtered links are kept for audit and are never
    deleted, so they come back here too unless `eligible` narrows it."""

    stmt = select(TelegramEvidenceUrl).where(
        TelegramEvidenceUrl.parent_work_item_id == parent_work_item_id
    )
    if eligible is not None:
        stmt = stmt.where(TelegramEvidenceUrl.is_dispatchable.is_(eligible))
    return list(session.scalars(stmt.order_by(TelegramEvidenceUrl.created_at)).all())


def sub_work_items_for_parent(session: Session, parent_work_item_id: UUID) -> list[InvestigationTarget]:
    """The parent's sub-work-items, via the existing self-referencing
    discovered_from_target_id -- the same link the Complaint Details page
    already renders under a Telegram Work Item."""

    return list(session.scalars(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.discovered_from_target_id == parent_work_item_id,
            InvestigationTarget.deleted_at.is_(None),
        )
        .order_by(InvestigationTarget.created_at)
    ).all())


def eligible_links_without_sub_work_item(
    session: Session, parent_work_item_id: UUID,
) -> list[TelegramEvidenceUrl]:
    """Eligible links not yet backed by a sub-work-item -- what a later
    phase will turn into sub-work-items. Read-only; creates nothing."""

    return list(session.scalars(
        select(TelegramEvidenceUrl).where(
            TelegramEvidenceUrl.parent_work_item_id == parent_work_item_id,
            TelegramEvidenceUrl.is_dispatchable.is_(True),
            TelegramEvidenceUrl.investigation_target_id.is_(None),
        )
    ).all())


def attach_sub_work_item(
    session: Session, link: TelegramEvidenceUrl, sub_work_item: InvestigationTarget,
) -> TelegramEvidenceUrl:
    """Record that an eligible link became this sub-work-item.

    Validated rather than trusted, because each rule it enforces is one a
    bad write could silently break:
      * only an ELIGIBLE link gets a sub-work-item -- a filtered link is
        not a Work Item;
      * the sub-work-item must be a child OF THIS LINK'S PARENT, so the
        link and the Work Item can never disagree about the hierarchy;
      * a link maps to at most one sub-work-item.
    The canonical target is copied from the sub-work-item, keeping the
    link on the same identity the existing duplicate logic uses.
    """

    if not link.is_dispatchable:
        raise DiscoveredLinkError(
            "Only an eligible link can become a sub-work-item; this one was filtered out."
        )
    if sub_work_item.discovered_from_target_id != link.parent_work_item_id:
        raise DiscoveredLinkError(
            "That Work Item is not a sub-work-item of this link's parent."
        )
    if link.investigation_target_id is not None and link.investigation_target_id != sub_work_item.id:
        raise DiscoveredLinkError("This link is already attached to a different sub-work-item.")

    link.investigation_target_id = sub_work_item.id
    link.indicator_id = sub_work_item.indicator_id
    session.flush()
    return link


def record_classification(
    session: Session, link: TelegramEvidenceUrl, *,
    classification: str, is_eligible: bool, excluded_reason: str | None = None,
) -> TelegramEvidenceUrl:
    """Store a classification decision on a link. The algorithm that MAKES
    the decision is a later phase; this only records it consistently.

    An excluded link must say why, and must not keep a sub-work-item --
    FILTERED is a different state from NOT_AVAILABLE, and a link that was
    never sent for investigation must not look as if it was.
    """

    if classification not in ALL_CLASSIFICATIONS:
        raise DiscoveredLinkError(f"Unknown classification {classification!r}.")
    if not is_eligible and not (excluded_reason and excluded_reason.strip()):
        raise DiscoveredLinkError("An excluded link must record why it was excluded.")
    if not is_eligible and link.investigation_target_id is not None:
        raise DiscoveredLinkError(
            "This link already has a sub-work-item, so it cannot be recorded as excluded."
        )

    link.classification = classification
    link.is_dispatchable = is_eligible
    link.skip_reason = None if is_eligible else excluded_reason.strip()
    session.flush()
    return link
