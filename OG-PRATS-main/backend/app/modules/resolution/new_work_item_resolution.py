"""Resolve one freshly-created Work Item against everything that already
exists — the single shared entry point for exact-match duplicate detection
and Report Intelligence linking, used synchronously at creation time.

This does NOT duplicate the matching logic in classification_service.py or
report_matching_service.py — it calls into the same functions those use
(find_match, the same indicator-grouping rule) so there is exactly one
definition of "what counts as a duplicate" in the whole system, whether it
runs as a batch CLI pass or synchronously when a Work Item is created.

Exact match only, everywhere:
  - Duplicate detection = same indicator_id (itself keyed by exact
    normalized value) — no fuzzy/substring/similarity matching at all.
  - Report Intelligence auto-linking = only find_match's true-exact tiers
    (indicator relationship / exact target / IOC exact) — the "probable
    filename" substring tier is deliberately excluded here, since this
    feature's spec explicitly forbids substring matching for auto-linking.
"""

from __future__ import annotations

from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from app.models.indicator import Indicator
from app.models.investigation_target import InvestigationTarget
from app.models.work_item_report import WorkItemReport
from app.modules.resolution.repeated_work_item_service import inherit_from_group
from app.modules.resolution.report_matching_service import (
    MATCH_EXACT_TARGET,
    MATCH_INDICATOR_RELATIONSHIP,
    MATCH_IOC_EXACT,
    find_match,
    materialize_match,
)

CLASSIFICATION_ORIGINAL = "original"
CLASSIFICATION_DUPLICATE = "duplicate"
CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE = "previously_not_available"
CLASSIFICATION_NEW_INVESTIGATION = "new_investigation"

_TRUE_EXACT_MATCH_TYPES = frozenset({MATCH_INDICATOR_RELATIONSHIP, MATCH_EXACT_TARGET, MATCH_IOC_EXACT})


def resolve_new_work_item(session: Session, target: InvestigationTarget) -> str:
    """Call immediately after creating a Work Item that has an
    indicator_id. Returns the classification applied, so callers (e.g. the
    bulk-entry endpoint) can report it back to the Admin without a second
    query. Never blocks or removes the Work Item — every outcome keeps it
    attached to its complaint, exactly as required.
    """

    if target.indicator_id is None:
        target.investigation_classification = CLASSIFICATION_NEW_INVESTIGATION
        return CLASSIFICATION_NEW_INVESTIGATION

    # --- Exact-indicator duplicate check against ANY earlier Work Item,
    # in ANY complaint --- #
    earlier = session.scalar(
        select(InvestigationTarget)
        .where(
            InvestigationTarget.indicator_id == target.indicator_id,
            InvestigationTarget.id != target.id,
            InvestigationTarget.deleted_at.is_(None),
            # Ties on created_at are broken by id, deterministically.
            # Bulk-migrated rows share a created_at down to the
            # microsecond, and a strict `<` makes NONE of them earlier
            # than the others -- so every occurrence of a channel came
            # back "new_investigation" and no duplicate was ever detected
            # within a migrated batch. Comparing (created_at, id) gives a
            # stable total order, so exactly one row is the original and
            # the rest resolve to duplicates of it.
            tuple_(InvestigationTarget.created_at, InvestigationTarget.id)
            < tuple_(target.created_at, target.id),
        )
        .order_by(InvestigationTarget.created_at.asc(), InvestigationTarget.id.asc())
        .limit(1)
    )

    if earlier is not None:
        # Always resolve to the ULTIMATE original — never chain a
        # duplicate-of-a-duplicate.
        original = earlier
        if earlier.duplicate_of_target_id is not None:
            resolved = session.get(InvestigationTarget, earlier.duplicate_of_target_id)
            if resolved is not None:
                original = resolved

        original_has_report = session.scalar(
            select(WorkItemReport).where(WorkItemReport.investigation_target_id == original.id)
        ) is not None

        if original.status == "not_available" and not original_has_report:
            # A previous Not Available result is NOT automatically treated
            # as resolved — the admin/analyst decides whether to reverify.
            target.investigation_classification = CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE
            target.duplicate_of_target_id = original.id
            target.classification_source = "auto"
            # Still the same target and still someone's work, even though
            # the previous result was Not Available and the status is
            # deliberately left for a person to decide.
            inherit_from_group(session, target)
            return CLASSIFICATION_PREVIOUSLY_NOT_AVAILABLE

        target.investigation_classification = CLASSIFICATION_DUPLICATE
        target.duplicate_of_target_id = original.id
        target.classification_source = "auto"
        # The same work, in another complaint -- so it belongs to whoever
        # already owns it. Without this a new occurrence of an
        # already-completed target came out Completed, with the report
        # attached, and Unassigned: work that looked like nobody's.
        inherit_from_group(session, target)
        if original_has_report:
            target.status = "completed"
            report_id = session.scalar(
                select(WorkItemReport.report_document_id).where(
                    WorkItemReport.investigation_target_id == original.id
                )
            )
            if report_id is not None:
                existing_ref = session.scalar(
                    select(WorkItemReport).where(
                        WorkItemReport.investigation_target_id == target.id,
                        WorkItemReport.report_document_id == report_id,
                    )
                )
                if existing_ref is None:
                    session.add(
                        WorkItemReport(
                            investigation_target_id=target.id, report_document_id=report_id,
                            attachment_type="existing", notes="Auto-linked: duplicate of an existing investigation.",
                        )
                    )
        return CLASSIFICATION_DUPLICATE

    # --- No existing duplicate — check Report Intelligence, TRUE exact
    # matches only. Substring/"probable" matches are deliberately never
    # auto-linked here. --- #
    indicator = session.get(Indicator, target.indicator_id)
    if indicator is not None:
        outcome = find_match(session, target, indicator)
        if outcome.match_type in _TRUE_EXACT_MATCH_TYPES:
            materialize_match(session, target, outcome)
            target.investigation_classification = CLASSIFICATION_ORIGINAL
            target.classification_source = "auto"
            target.status = "completed"
            return CLASSIFICATION_ORIGINAL

    target.investigation_classification = CLASSIFICATION_NEW_INVESTIGATION
    target.classification_source = "auto"
    return CLASSIFICATION_NEW_INVESTIGATION
