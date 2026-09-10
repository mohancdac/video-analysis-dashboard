"""Re-run the classifier over already-crawled channels, in place.

Pure database work — reads stored evidence and rewrites language/risk/classification, so it
costs no Telegram API calls and can be run any time the scoring logic changes.

    python -m crawler.adapters.persistence.postgres.channel_rescorer --run default
    python -m crawler.adapters.persistence.postgres.channel_rescorer --run default --dry-run

It is also the rescorer `investigation_actions_use_case` and `ocr_rescore_use_case` are given:
they take it as an argument, and this is the one the app supplies.
"""

import argparse
from collections import defaultdict

from crawler.adapters.persistence.postgres.channel_evidence_repository import ChannelEvidenceRepository
from crawler.adapters.persistence.postgres.channel_repository import ChannelRepository
from crawler.adapters.persistence.postgres.connection import run_connection
from crawler.domain.extraction import extractors


def rescore_channel(run, channel_id):
    """Re-runs the classifier over one channel's *already stored* messages.

    The single-channel counterpart to rescore() below, for the Investigation page's re-scan
    button. Same inputs, same writer — it just skips loading the whole run into memory. Costs
    no Telegram API calls, so it is safe to press any time the scoring logic or keyword lists
    change. Returns (old_risk, old_result, new_risk, new_result).
    """
    with run_connection(run) as conn:
        cur = conn.cursor()
        cur.execute("""SELECT title, username, description, risk_score, classifier_result
                       FROM channels WHERE channel_id = %s""", (channel_id,))
        row = cur.fetchone()
        if not row:
            return None
        title, uname, desc, old_risk, old_res = row

        # Shared with channel_reclassifier.reclassify_run, which used to carry a near-identical copy of this
        # SQL. Adding image text to one and not the other is how two pages end up disagreeing
        # about a risk score. It also brings in OCR text — see ChannelEvidenceRepository.
        texts, media_count, domains = ChannelEvidenceRepository(conn).scoring_inputs(channel_id)

        language, risk, result, reasons, india = extractors.analyze_channel(
            title or "", uname or "", desc or "", texts, media_count, sorted(domains))
        ChannelRepository(conn).set_classification(channel_id, language, risk, result, reasons, india)
        ChannelRepository(conn).mark_ocr_scored(channel_id)
    return (old_risk or 0), old_res, risk, result


def rescore_stale_ocr(run, limit=None):
    """Rescore only the channels whose images have been read since they were last scored.

    The counterpart to a full `rescore`: after a batch of OCR results lands, most channels are
    unchanged and re-analysing all 2,000 of them would spend minutes to reproduce the same
    numbers. Returns [(channel_id, old_risk, old_result, new_risk, new_result)] for those that
    actually moved, so the caller can report what changed rather than how much work it did.
    """
    with run_connection(run) as conn:
        conn.autocommit = True
        stale = ChannelRepository(conn).needing_ocr_rescore(limit=limit)

    changed = []
    for channel_id in stale:
        outcome = rescore_channel(run, channel_id)
        if outcome is None:
            continue
        old_risk, old_res, new_risk, new_res = outcome
        if (old_risk, old_res) != (new_risk, new_res):
            changed.append((channel_id, old_risk, old_res, new_risk, new_res))
    return len(stale), changed


def rescore(run, dry_run=False):
    with run_connection(run) as conn:
        conn.autocommit = False
        cur = conn.cursor()

        cur.execute("SELECT channel_id, title, username, description, risk_score, classifier_result FROM channels")
        channels = cur.fetchall()

        # Load the evidence once and group in memory — one query each beats 3 per channel.
        texts_by_ch, media_by_ch = defaultdict(list), defaultdict(int)
        cur.execute("SELECT channel_id, raw_text, has_media FROM message_evidence")
        for cid, raw, has_media in cur.fetchall():
            texts_by_ch[cid].append(raw or "")
            if has_media:
                media_by_ch[cid] += 1

        doms_by_ch = defaultdict(set)
        cur.execute("SELECT md.channel_id, d.domain FROM message_domains md JOIN domains d ON d.id = md.domain_id")
        for cid, dom in cur.fetchall():
            doms_by_ch[cid].add(dom)

        changed, promoted, demoted = [], 0, 0
        for cid, title, uname, desc, old_risk, old_res in channels:
            language, risk, result, reasons, india = extractors.analyze_channel(
                title or "", uname or "", desc or "",
                texts_by_ch.get(cid, []), media_by_ch.get(cid, 0), sorted(doms_by_ch.get(cid, ())))
            if risk == (old_risk or 0) and result == old_res:
                continue
            changed.append((cid, title, old_risk or 0, old_res, risk, result))
            promoted += risk > (old_risk or 0)
            demoted += risk < (old_risk or 0)
            if not dry_run:
                ChannelRepository(conn).set_classification(cid, language, risk, result, reasons, india)

        if dry_run:
            conn.rollback()
        else:
            conn.commit()

    print(f"\n[{run}] {len(changed)} of {len(channels)} channels changed "
          f"({promoted} scored higher, {demoted} lower){' — DRY RUN, nothing written' if dry_run else ''}")
    for cid, title, orisk, ores, risk, res in sorted(changed, key=lambda r: r[4] - r[2], reverse=True)[:25]:
        print(f"  {orisk:>3} -> {risk:>3}  {(title or '')[:34]:36} {ores or '-'}  ->  {res}")
    if len(changed) > 25:
        print(f"  ... and {len(changed) - 25} more")
    return changed


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default="default", help="run/schema to rescore (default: default)")
    ap.add_argument("--dry-run", action="store_true", help="report changes without writing them")
    args = ap.parse_args()
    rescore(args.run, args.dry_run)
