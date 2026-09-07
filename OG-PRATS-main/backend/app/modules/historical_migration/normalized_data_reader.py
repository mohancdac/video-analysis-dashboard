"""Reader for the pre-structured "Normalized Data (07 Aug)" sheet.

Unlike the raw weekly register (xlsx_reader.py), this sheet is mostly one
row per (Complaint, Game) pair with explicit platform flags. BUT a large
fraction of GameName cells (confirmed: 67% of rows, 127 of 167 complaints
in the real workbook) are not clean short names at all — they are entire
raw complaint bodies pasted verbatim (boilerplate, multiple URLs,
"Channel:"/"Chat ID:" metadata blocks), not yet manually normalized.
Storing those verbatim would recreate exactly the paragraph-as-target-name
noise this whole effort exists to eliminate.

So: a GameName cell is used AS-IS only when it looks like a genuine short
name (single line, no URL, reasonably short — "Chingari", "1CEO",
"NitinOnlineHub"). Anything messier is routed through the same tested
semantic extractor used for the raw weekly register, which can correctly
yield zero, one, or several real targets from one messy cell.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from app.modules.historical_migration.target_extraction import classify_targets_from_text

PLATFORM_COLUMNS = {
    "website": ("Web", "StatusWeb"),
    "android": ("Android", "StatusAndroid"),
    "ios": ("iOS", "StatusIOS"),
    "telegram": ("Telegram", "StatusTelegram"),
}

_STATUS_MAP = {
    "completed": "completed",
    "not available": "not_available",
    "pending": "pending",
}

_CLEAN_CELL_MAX_LENGTH = 60


def _is_clean_short_name(value: str) -> bool:
    """A cell that's short, single-line, and has no URL — genuinely just a
    name like 'Chingari' or 'NitinOnlineHub', not free text to extract from."""

    if "\n" in value or "http" in value.lower():
        return False
    return len(value) <= _CLEAN_CELL_MAX_LENGTH


@dataclass(frozen=True, slots=True)
class NormalizedWorkItem:
    complaint_number: str
    file_name: str | None
    game_name: str
    platform: str
    status: str
    total_count: float | None
    source: str = "clean"  # 'clean' (used verbatim) | 'extracted' (pulled from a messy cell)


def _clean_complaint_number(value: object) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())


def _map_status(raw: object) -> str:
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return "pending"
    return _STATUS_MAP.get(str(raw).strip().lower(), "pending")


def _display_name_for(target) -> str:
    """A clean, storable name — the domain for a website (never the full
    URL with its tracking query string), the bare handle for a Telegram
    channel (never the 'telegram:' internal prefix)."""

    from app.modules.historical_migration.normalization import normalize_indicator

    normalized = normalize_indicator(target.indicator_type, target.raw_value)
    if target.indicator_type == "telegram" and normalized.startswith("telegram:"):
        return normalized.split(":", 1)[1]
    return normalized


def read_normalized_work_items(xlsx_path: Path, sheet_name: str = "Normalized Data (07 Aug)") -> list[NormalizedWorkItem]:
    """One NormalizedWorkItem per (complaint, target, platform). For a
    clean cell this matches the sheet's own flags exactly (Android=1 +
    iOS=1 -> two Work Items for that one name). For a messy cell, the
    row's platform flags are applied to every genuine target extracted
    from it — a row flagged Telegram whose cell lists three channels
    yields three Telegram Work Items, not one garbled one."""

    df = pd.read_excel(xlsx_path, sheet_name=sheet_name, header=0)
    items: list[NormalizedWorkItem] = []

    for _, row in df.iterrows():
        complaint_number = _clean_complaint_number(row["ComplaintNo"])
        raw_game_name = str(row["GameName"]).strip() if pd.notna(row.get("GameName")) else None
        if not raw_game_name:
            continue
        file_name = str(row["FileName"]).strip() if pd.notna(row.get("FileName")) else None
        total_count = float(row["TotalCount"]) if pd.notna(row.get("TotalCount")) else None

        active_platforms = [
            platform for platform, (flag_col, _) in PLATFORM_COLUMNS.items()
            if pd.notna(row.get(flag_col)) and int(row.get(flag_col)) == 1
        ]
        if not active_platforms:
            continue

        if _is_clean_short_name(raw_game_name):
            for platform in active_platforms:
                status_col = PLATFORM_COLUMNS[platform][1]
                items.append(
                    NormalizedWorkItem(
                        complaint_number=complaint_number, file_name=file_name, game_name=raw_game_name,
                        platform=platform, status=_map_status(row.get(status_col)), total_count=total_count,
                        source="clean",
                    )
                )
            continue

        # Extract genuine targets, then collapse by NORMALIZED value — many
        # paths on the same domain (site.com/a, site.com/b, site.com/c)
        # are ONE Work Item, not one per URL. This is the same principle
        # applied everywhere else in this project.
        from app.modules.historical_migration.normalization import normalize_indicator

        extracted = classify_targets_from_text(raw_game_name, "game_name")
        primary = [t for t in extracted if t.role == "primary"]
        if not primary:
            # Nothing extractable at all (pure boilerplate/prose, no real
            # target) — never fabricate a Work Item from it.
            continue

        seen_normalized: set[tuple[str, str]] = set()
        deduped_primary = []
        for target in primary:
            key = (target.indicator_type, normalize_indicator(target.indicator_type, target.raw_value))
            if key in seen_normalized:
                continue
            seen_normalized.add(key)
            deduped_primary.append(target)

        for platform in active_platforms:
            status_col = PLATFORM_COLUMNS[platform][1]
            status = _map_status(row.get(status_col))
            # Only apply extracted targets whose OWN detected type matches
            # this row's flagged platform (a telegram handle never becomes
            # a "website" Work Item just because the row also has Web=1).
            matching = [t for t in deduped_primary if t.indicator_type == platform] if platform in ("website", "telegram") else deduped_primary
            targets_for_platform = matching or (deduped_primary if platform in ("android", "ios") else [])
            for target in targets_for_platform:
                clean_name = _display_name_for(target)
                items.append(
                    NormalizedWorkItem(
                        complaint_number=complaint_number, file_name=file_name, game_name=clean_name,
                        platform=platform, status=status, total_count=total_count, source="extracted",
                    )
                )

    # Final pass: the same (complaint, platform, target) can legitimately
    # come from more than one source ROW for the same complaint (e.g. a
    # domain mentioned in both a raw-paste row and a separate clean-name
    # row) — dedupe globally per complaint so nothing gets created twice.
    seen_global: set[tuple[str, str, str]] = set()
    deduped_items: list[NormalizedWorkItem] = []
    for item in items:
        key = (item.complaint_number, item.platform, item.game_name.strip().lower())
        if key in seen_global:
            continue
        seen_global.add(key)
        deduped_items.append(item)

    return deduped_items


def read_historical_complaint_numbers(xlsx_path: Path, sheet_name: str = "Complaint Status Rollup") -> set[str]:
    """Every complaint number in the workbook's rollup — used as the
    reliable signal for 'this DB complaint came from the historical
    migration' vs. 'this is live data created through the normal UI'."""

    df = pd.read_excel(xlsx_path, sheet_name=sheet_name, header=0)
    return {_clean_complaint_number(v) for v in df["ComplaintNo"].dropna()}