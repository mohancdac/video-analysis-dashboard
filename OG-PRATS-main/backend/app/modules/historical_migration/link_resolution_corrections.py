"""Manual corrections to the Link Resolution sheet in
Status_07Aug_Dashboard.xlsx, as explicitly authorized by manual review.

This is an OVERLAY, not a second duplicate-detection system: these
corrections are consulted BEFORE automated inference runs for the specific
rows named here, and automated inference is left untouched for everything
else. Every entry below was verified against the actual uploaded workbook
(row-by-row, cross-checked against the task's own description) before
being encoded — two of the task's originally-described entries did not
match the actual data and are flagged as discrepancies instead of forced.

"Entry N" throughout refers to the Excel row number (1-indexed, header =
row 1) in the "Link Resolution" sheet.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class LinkCorrection:
    excel_row: int
    raw_value: str  # the value actually present at this row, verified against the real file
    canonical_target: str | None  # normalized target this row should resolve to; None = invalid/exclude
    platform: str | None  # website/telegram/android/ios; None = not applicable (invalid entry)
    resolution: str  # 'original' | 'duplicate' | 'invalid' | 'needs_manual_review'
    duplicate_of_row: int | None = None  # points to another LinkCorrection.excel_row, the canonical one
    note: str = ""


# --------------------------------------------------------------------- #
# CASE 1 — ACE777 (§2.A)
# --------------------------------------------------------------------- #
# Verified: rows 325/326 are genuinely 'ace777gamevip' / 'ace777gamevip.com',
# both under complaint 128-2026 — the same underlying website. Row 16 is
# '2ft.me' (complaint 21) — NOT ace777-related despite the task's
# description. Flagged as a discrepancy rather than forced.
ACE777_325 = LinkCorrection(325, "ace777gamevip", "ace777gamevip.com", "website", "original")
ACE777_326 = LinkCorrection(
    326, "ace777gamevip.com", "ace777gamevip.com", "website", "duplicate", duplicate_of_row=325,
    note="Same site as row 325, both complaint 128-2026 — same complaint, same target, collapse to one indicator.",
)

# --------------------------------------------------------------------- #
# CASE — Entry 327 (§2.B) — explicitly NOT resolved, per instruction
# --------------------------------------------------------------------- #
ENTRY_327 = LinkCorrection(
    327, "admin handle", None, None, "needs_manual_review",
    note="Value is the literal placeholder text 'admin handle', not an actual handle — cannot be "
    "confidently resolved from the workbook. Left for manual review, per explicit instruction not "
    "to blindly infer or merge this entry.",
)

# --------------------------------------------------------------------- #
# CASE — Entries 333-339 (§2.C), re-read and corrected
# --------------------------------------------------------------------- #
ENTRY_333 = LinkCorrection(333, "app:1471983807", "app:1471983807", "ios", "original", note="Numeric App Store ID format.")
ENTRY_334 = LinkCorrection(334, "app:6757710289", "app:6757710289", "ios", "original", note="Numeric App Store ID format.")
ENTRY_335 = LinkCorrection(335, "app:6759654740", "app:6759654740", "ios", "original", note="Numeric App Store ID format.")
ENTRY_336 = LinkCorrection(
    336, "app:com.dts.freefiremax", "Free Fire", "android", "original",
    note="Reverse-domain Android package name for Free Fire Max — Platform=Android, Target=Free Fire, exactly as specified.",
)
ENTRY_337 = LinkCorrection(
    337, "app:com.grazieki.kingpin", "app:com.grazieki.kingpin", "android", "original",
    note="Reverse-domain Android package name.",
)
ENTRY_338 = LinkCorrection(
    338, "arget intermediary infrastructure", None, None, "invalid",
    note="Truncated text fragment ('arget' = 'target' with the leading letters cut off) from a "
    "descriptive remark, not an investigation target.",
)
ENTRY_339 = LinkCorrection(
    339, "at present", None, None, "invalid",
    note="A generic phrase fragment from free text, not an investigation target.",
)

# --------------------------------------------------------------------- #
# CASE — Explicit duplicates (§2.D)
# --------------------------------------------------------------------- #
# 352/610/665 (all complaint 94/2026) are single-word fragments matching
# the known 17-channel Telegram block from that same complaint (see
# KNOWN_TELEGRAM_CHANNEL_NAMES in target_extraction.py) — almost certainly
# tokenization fragments of Betting / IPLBetting-IPLPrediction / LudoBetting.
ENTRY_352 = LinkCorrection(
    352, "betting", "telegram:betting", "telegram", "duplicate",
    note="Fragment of the known channel 'Betting' from the complaint 94/2026 17-channel Telegram block.",
)
ENTRY_433 = LinkCorrection(
    433, "domain", None, None, "invalid", note="Bare generic word ('domain'), not an actual domain name.",
)
ENTRY_592 = LinkCorrection(
    592, "i.www.goldensattamatka.com", "goldensattamatka.com", "website", "original",
    note="Leading 'i.' extraction-prefix artifact stripped — real target is goldensattamatka.com.",
)
ENTRY_594 = LinkCorrection(
    594, "imsva91-ctp.trendmicro.com:443", None, None, "invalid",
    note="Trend Micro tracking/security-scanner wrapper domain — already excluded by the existing "
    "_TRACKING_WRAPPER_DOMAIN_HINTS detection; listed here for completeness.",
)
ENTRY_610 = LinkCorrection(
    610, "ipl", "telegram:iplbetting", "telegram", "duplicate",
    note="Fragment of a known IPL-related channel (IPLBetting/IPLPrediction) from the same complaint 94/2026 block.",
)
ENTRY_665 = LinkCorrection(
    665, "ludo", "telegram:ludobetting", "telegram", "duplicate",
    note="Fragment of the known channel 'LudoBetting' from the same complaint 94/2026 block.",
)
ENTRY_764 = LinkCorrection(764, "rajluck", "rajluck.co", "website", "original")
ENTRY_765 = LinkCorrection(
    765, "rajluck.co", "rajluck.co", "website", "duplicate", duplicate_of_row=764,
    note="Same domain as row 764 (bare name vs. with TLD) — same canonical target.",
)

# --------------------------------------------------------------------- #
# CASE — Entry 816 (§4) — inspected, cannot be confidently resolved
# --------------------------------------------------------------------- #
ENTRY_816 = LinkCorrection(
    816, "suspect username", None, None, "needs_manual_review",
    note="Value is the literal placeholder/category text 'suspect username', not an actual username — "
    "same class of problem as entry 327. No relationship invented, per explicit instruction.",
)

# --------------------------------------------------------------------- #
# CASE — Entries 866/877 (§4)
# --------------------------------------------------------------------- #
ENTRY_866 = LinkCorrection(
    866, "vone", "vone", "android", "duplicate",
    note="Repeated Vone occurrence — duplicate of the existing Vone investigation where represented.",
)
# DISCREPANCY: row 877 is actually 'winner11.ind.in' (complaint 62/2026), not
# Chingari as the task describes. The real 'chingari' entry in this sheet is
# at Excel row 383 (complaint 2.0). Both are recorded as their own
# corrections below rather than forcing the task's stated row number onto
# data that doesn't support it.
ENTRY_877_DISCREPANCY = LinkCorrection(
    877, "winner11.ind.in", "winner11.ind.in", "website", "original",
    note="DISCREPANCY: the task describes row 877 as 'Chingari', but the actual workbook value here "
    "is 'winner11.ind.in' (complaint 62/2026) — an unrelated website. Not forced into the Chingari "
    "relationship; flagged for manual review of which row the reviewer actually meant.",
)
ENTRY_383_CHINGARI = LinkCorrection(
    383, "chingari", "Chingari", "android", "original",
    note="The actual 'chingari' row in this sheet (complaint 2.0) — kept as its own valid canonical "
    "target, per the task's instruction not to merge Chingari into Vone.",
)

# CASE 1's row 16, also flagged rather than forced:
ENTRY_16_DISCREPANCY = LinkCorrection(
    16, "2ft.me", "2ft.me", "website", "needs_manual_review",
    note="DISCREPANCY: the task groups row 16 with the ACE777 relationship (rows 325/326), but the "
    "actual workbook value here is '2ft.me' (complaint 21) — unrelated to ace777gamevip (complaint "
    "128-2026). Left un-merged; flagged for manual review of which row the reviewer actually meant.",
)


ALL_CORRECTIONS: dict[int, LinkCorrection] = {
    c.excel_row: c
    for c in (
        ENTRY_16_DISCREPANCY, ACE777_325, ACE777_326, ENTRY_327,
        ENTRY_333, ENTRY_334, ENTRY_335, ENTRY_336, ENTRY_337, ENTRY_338, ENTRY_339,
        ENTRY_352, ENTRY_433, ENTRY_592, ENTRY_594, ENTRY_610, ENTRY_665,
        ENTRY_764, ENTRY_765, ENTRY_816, ENTRY_866, ENTRY_877_DISCREPANCY, ENTRY_383_CHINGARI,
    )
}

# Entries whose canonical_target is None are never valid investigation
# targets under any circumstance — reused by the reconciliation script's
# invalid-indicator cleanup.
INVALID_ROW_NUMBERS: frozenset[int] = frozenset(
    row for row, c in ALL_CORRECTIONS.items() if c.resolution == "invalid"
)

NEEDS_MANUAL_REVIEW_ROW_NUMBERS: frozenset[int] = frozenset(
    row for row, c in ALL_CORRECTIONS.items() if c.resolution == "needs_manual_review"
)
