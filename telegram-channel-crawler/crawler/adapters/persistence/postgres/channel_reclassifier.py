"""Re-score every channel in a run from what is already stored.

The adapter half of `reclassify_use_case`: the use case takes a reclassifier as an argument
and this is the one the app supplies. It opens its own connection, which is why it is here
and not there — a use case does no I/O of its own.

Purely local. No Telegram calls, so it is safe to run whenever the classifier changes.
"""

from crawler.adapters.persistence.postgres.channel_evidence_repository import (
    ChannelEvidenceRepository,
)
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.connection import DEFAULT_RUN, run_connection
from crawler.domain.extraction import extractors


def reclassify_run(run=None):
    """Re-scores every channel in a run from already-stored data (messages, domains, media).

    This is a purely LOCAL analysis pass — no Telegram API calls — so it's safe to run any
    time to refresh classifications after the classifier logic changes (e.g. the structured
    tiered-evidence upgrade). Returns (channels_updated, tier_counts)."""
    updated = 0
    tiers = {"High Risk (Gambling)": 0, "Medium Risk": 0, "Low Risk / Clean": 0,
             "Unclassified (0 Messages)": 0}
    with run_connection(run or DEFAULT_RUN) as conn:
        conn.autocommit = True
        channels = ChannelRepository(conn)
        with conn.cursor() as cur:
            cur.execute("SELECT channel_id, title, username, description FROM channels")
            channels = cur.fetchall()

        for channel_id, title, username, desc in channels:
            message_texts, media_count, domains = ChannelEvidenceRepository(conn).scoring_inputs(channel_id)

            language, risk, result, reasons, india = extractors.analyze_channel(
                title or "", username or "", desc or "", message_texts, media_count, domains)
            channels.set_classification(channel_id, language, risk, result, reasons, india)
            channels.mark_ocr_scored(channel_id)
            updated += 1
            tiers[result] = tiers.get(result, 0) + 1
    return updated, tiers
