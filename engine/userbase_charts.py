"""
engine/userbase_charts.py

Generates crisp, high-DPI SimilarWeb-style PNG visual charts directly from
live SimilarWeb REST API payloads for embedding alongside the 12-row
Userbase Details table in C-DAC DOCX/PDF forensic assessment reports.
"""

from pathlib import Path
from typing import Dict, Any, List, Optional
from PIL import Image, ImageDraw, ImageFont

# Palette matching SimilarWeb Pro UI screenshots
BG_WHITE = (255, 255, 255)
BG_HEADER = (248, 250, 252)
BORDER_COL = (203, 213, 225)
GRID_COL = (226, 232, 240)
NAVY_TEXT = (15, 23, 42)
MUTED_TEXT = (100, 116, 139)
ROYAL_BLUE = (74, 101, 246)
TEAL_ACCENT = (20, 184, 166)
AMBER_ACCENT = (245, 158, 11)
TRACK_BG = (233, 238, 246)

_FONT_REGULAR_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
_FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    cands = _FONT_BOLD_CANDIDATES if bold else _FONT_REGULAR_CANDIDATES
    for p in cands:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def fmt_compact(val: Optional[float]) -> str:
    """Formats counts into human-readable compact figures (e.g. 220.66M, 863.9K)."""
    if val is None:
        return "NA"
    n = float(val)
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return f"{int(round(n)):,}"


def fmt_duration(sec: Optional[float]) -> str:
    if sec is None or sec <= 0:
        return "NA"
    s = int(round(float(sec)))
    m, r = divmod(s, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h:02d}:{m:02d}:{r:02d}"
    return f"{m:02d}:{r:02d}"


def _short_month(yyyy_mm: str) -> str:
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    try:
        y, m = yyyy_mm.split("-")
        return f"{names[int(m) - 1]} '{y[2:]}"
    except Exception:
        return yyyy_mm


def _start_card(w: int, h: int, title: str, subtitle: str):
    img = Image.new("RGB", (w, h), BG_WHITE)
    draw = ImageDraw.Draw(img)
    # Outer crisp card border
    draw.rounded_rectangle([1, 1, w - 2, h - 2], radius=10, fill=BG_WHITE, outline=BORDER_COL, width=2)
    # Header strip
    draw.rectangle([2, 2, w - 3, 66], fill=BG_HEADER)
    draw.line([(2, 66), (w - 3, 66)], fill=BORDER_COL, width=1)
    f_title = _load_font(22, bold=True)
    f_sub = _load_font(15, bold=False)
    draw.text((22, 12), title, fill=NAVY_TEXT, font=f_title)
    draw.text((22, 41), subtitle, fill=MUTED_TEXT, font=f_sub)
    return img, draw


def _render_vertical_bars(
    out_path: Path,
    title: str,
    subtitle: str,
    bars: List[Dict[str, Any]],
    footer: str = "",
    w: int = 960,
    h: int = 340,
) -> Optional[str]:
    if not bars:
        return None
    img, draw = _start_card(w, h, title, subtitle)
    n = len(bars)
    dense = n >= 11
    f_val = _load_font(11 if dense else 15, bold=True)
    f_lbl = _load_font(11 if dense else 14, bold=False)
    f_foot = _load_font(14, bold=False)

    top_y = 95
    bot_y = h - (58 if footer else 42)
    left_x = 46 if dense else 52
    right_x = w - (22 if dense else 28)
    chart_w = right_x - left_x
    chart_h = bot_y - top_y

    # Subtle horizontal gridlines
    for frac in (0.25, 0.5, 0.75, 1.0):
        gy = int(bot_y - chart_h * frac)
        draw.line([(left_x, gy), (right_x, gy)], fill=GRID_COL, width=1)
    draw.line([(left_x, bot_y), (right_x, bot_y)], fill=MUTED_TEXT, width=2)

    max_v = max((float(b["value"]) for b in bars), default=1.0) or 1.0
    slot_w = chart_w / max(n, 1)
    bar_w = min(68, max(18, int(slot_w * 0.56)))

    for idx, b in enumerate(bars):
        v = max(0.0, float(b["value"]))
        bh = int((v / max_v) * (chart_h - 14))
        cx = int(left_x + slot_w * (idx + 0.5))
        x0 = cx - bar_w // 2
        x1 = cx + bar_w // 2
        y1 = bot_y
        y0 = max(top_y, y1 - max(bh, 4 if v > 0 else 2))
        col = b.get("color", ROYAL_BLUE)
        draw.rounded_rectangle([x0, y0, x1, y1], radius=4, fill=col)

        # Value label centered above bar
        v_txt = str(b["value_label"])
        bbox = draw.textbbox((0, 0), v_txt, font=f_val)
        tw = bbox[2] - bbox[0]
        draw.text((cx - tw // 2, y0 - 20), v_txt, fill=NAVY_TEXT, font=f_val)

        # Category label centered below axis
        lbl = str(b["label"])[:14]
        lb = draw.textbbox((0, 0), lbl, font=f_lbl)
        lw = lb[2] - lb[0]
        draw.text((cx - lw // 2, bot_y + 8), lbl, fill=MUTED_TEXT, font=f_lbl)

    if footer:
        draw.text((22, h - 26), footer, fill=MUTED_TEXT, font=f_foot)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG", optimize=True)
    return str(out_path)


def _render_ranked_bars(
    out_path: Path,
    title: str,
    subtitle: str,
    rows: List[Dict[str, Any]],
    col_header_left: str = "Entity",
    col_header_right: str = "Share",
    w: int = 920,
) -> Optional[str]:
    if not rows:
        return None
    row_h = 40
    top_pad = 104
    h = top_pad + len(rows) * row_h + 18
    img, draw = _start_card(w, h, title, subtitle)

    f_hdr = _load_font(15, bold=True)
    f_row = _load_font(16, bold=False)
    f_val = _load_font(16, bold=True)

    # Table column header bar
    draw.rectangle([2, 68, w - 3, 100], fill=(241, 245, 249))
    draw.text((26, 75), "#", fill=MUTED_TEXT, font=f_hdr)
    draw.text((70, 75), col_header_left, fill=MUTED_TEXT, font=f_hdr)
    draw.text((w - 300, 75), col_header_right, fill=MUTED_TEXT, font=f_hdr)
    draw.line([(2, 100), (w - 3, 100)], fill=BORDER_COL, width=1)

    max_v = max((float(r["value"]) for r in rows), default=1.0) or 1.0
    track_x0 = w - 210
    track_x1 = w - 28
    track_w = track_x1 - track_x0

    for idx, r in enumerate(rows):
        ry = top_pad + idx * row_h
        if idx > 0:
            draw.line([(20, ry - 4), (w - 20, ry - 4)], fill=GRID_COL, width=1)
        draw.text((26, ry + 6), str(idx + 1), fill=MUTED_TEXT, font=f_row)
        lbl = str(r["label"])[:46]
        draw.text((70, ry + 6), lbl, fill=NAVY_TEXT, font=f_row)

        val_txt = str(r["value_label"])
        draw.text((w - 295, ry + 6), val_txt, fill=NAVY_TEXT, font=f_val)

        frac = min(1.0, max(0.02, float(r["value"]) / max_v))
        draw.rounded_rectangle([track_x0, ry + 11, track_x1, ry + 23], radius=4, fill=TRACK_BG)
        draw.rounded_rectangle(
            [track_x0, ry + 11, track_x0 + max(8, int(track_w * frac)), ry + 23],
            radius=4,
            fill=r.get("color", ROYAL_BLUE),
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG", optimize=True)
    return str(out_path)


def _render_kpi_tiles(
    out_path: Path,
    title: str,
    subtitle: str,
    tiles: List[Dict[str, str]],
    w: int = 920,
    h: int = 196,
) -> Optional[str]:
    if not tiles:
        return None
    img, draw = _start_card(w, h, title, subtitle)
    f_lbl = _load_font(14, bold=False)
    f_val = _load_font(26, bold=True)
    f_sub = _load_font(13, bold=False)

    n = len(tiles)
    pad = 22
    gap = 14
    tile_w = (w - 2 * pad - gap * (n - 1)) // n
    y0, y1 = 82, h - 18

    for idx, t in enumerate(tiles):
        x0 = pad + idx * (tile_w + gap)
        x1 = x0 + tile_w
        draw.rounded_rectangle([x0, y0, x1, y1], radius=8, fill=BG_HEADER, outline=GRID_COL, width=1)
        draw.rectangle([x0, y0, x0 + 5, y1], fill=t.get("accent", ROYAL_BLUE))
        draw.text((x0 + 16, y0 + 12), t["label"][:24], fill=MUTED_TEXT, font=f_lbl)
        draw.text((x0 + 16, y0 + 36), t["value"][:18], fill=NAVY_TEXT, font=f_val)
        if t.get("sub"):
            draw.text((x0 + 16, y0 + 72), t["sub"][:26], fill=MUTED_TEXT, font=f_sub)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG", optimize=True)
    return str(out_path)


def _render_device_split(payload: Dict[str, Any], out_path: Path, w: int = 920, h: int = 190) -> Optional[str]:
    mob = float(payload.get("mobile_share_pct") or 0.0)
    dsk = float(payload.get("desktop_share_pct") or 0.0)
    if mob <= 0 and dsk <= 0:
        return None
    dom = payload.get("resolved_domain") or payload.get("domain") or "Target"
    sub = f"{payload.get('start_month')} to {payload.get('end_month')}  |  Worldwide Traffic"
    img, draw = _start_card(w, h, f"Device Distribution - {dom}", sub)

    f_big = _load_font(22, bold=True)
    f_lbl = _load_font(15, bold=False)

    draw.text((28, 84), f"Mobile Web: {mob:.1f}% ({fmt_compact(payload.get('mobile_visits_6m'))})", fill=ROYAL_BLUE, font=f_big)
    right_txt = f"Desktop: {dsk:.1f}% ({fmt_compact(payload.get('desktop_visits_6m'))})"
    rb = draw.textbbox((0, 0), right_txt, font=f_big)
    draw.text((w - 28 - (rb[2] - rb[0]), 84), right_txt, fill=TEAL_ACCENT, font=f_big)

    bar_x0, bar_x1, bar_y0, bar_y1 = 28, w - 28, 126, 158
    total_w = bar_x1 - bar_x0
    mob_w = int(total_w * (mob / 100.0))
    draw.rounded_rectangle([bar_x0, bar_y0, bar_x1, bar_y1], radius=8, fill=TEAL_ACCENT)
    if mob_w > 0:
        draw.rounded_rectangle([bar_x0, bar_y0, bar_x0 + max(12, mob_w), bar_y1], radius=8, fill=ROYAL_BLUE)
    draw.text((28, 166), "Source: SimilarWeb REST API v5 (web_source=mobile_web vs total)", fill=MUTED_TEXT, font=f_lbl)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG", optimize=True)
    return str(out_path)


def generate_userbase_parameter_charts(payload: Dict[str, Any], charts_dir: Path) -> Dict[str, str]:
    """
    Generates all applicable SimilarWeb-style PNG chart cards for an indexed
    `fetch_userbase_intelligence_6m` payload. Returns mapping {param_key: png_path}.
    Returns `{}` when domain is unindexed.
    """
    if not payload or not payload.get("indexed"):
        return {}

    charts: Dict[str, str] = {}
    dom = payload.get("resolved_domain") or payload.get("domain") or "target"
    start_m = payload.get("start_month", "")
    end_m = payload.get("end_month", "")
    win_lbl = f"{_short_month(start_m)} - {_short_month(end_m)}"
    try:
        sy, sm = map(int, start_m.split("-")[:2])
        ey, em = map(int, end_m.split("-")[:2])
        win_m = max(1, (ey - sy) * 12 + (em - sm) + 1)
    except Exception:
        win_m = len(payload.get("monthly_series") or []) or 15

    # 1. Total Visits KPI strip
    p = _render_kpi_tiles(
        charts_dir / "ub_total_visits.png",
        f"Traffic Scale Overview - {dom}",
        f"{win_lbl}  |  Worldwide & India Snapshot ({win_m} Months)",
        [
            {
                "label": f"Total Visits ({win_m}M)",
                "value": fmt_compact(payload.get("total_visits_6m")),
                "sub": f"{payload.get('active_months_count', 0)} active months",
                "accent": ROYAL_BLUE,
            },
            {
                "label": "Monthly Avg Visits",
                "value": fmt_compact(payload.get("avg_monthly_visits")),
                "sub": f"Latest ({payload.get('latest_month')}): {fmt_compact(payload.get('latest_month_visits'))}",
                "accent": TEAL_ACCENT,
            },
            {
                "label": f"India Traffic ({win_m}M)",
                "value": fmt_compact(payload.get("india_visits_6m")),
                "sub": f"{payload.get('india_share_pct', 0):.1f}% of total",
                "accent": AMBER_ACCENT,
            },
            {
                "label": "India / Global Rank",
                "value": f"#{int(payload['india_rank']):,}" if payload.get("india_rank") else "Unranked",
                "sub": f"Global: #{int(payload['global_rank']):,}" if payload.get("global_rank") else "Global: Unranked",
                "accent": ROYAL_BLUE,
            },
        ],
    )
    if p:
        charts["total_visits"] = p

    # 2. Age Distribution (only if API actually returned records)
    age_data = payload.get("age_demographics")
    if isinstance(age_data, dict):
        age_map = [
            ("18-24", age_data.get("age_18_to_24")),
            ("25-34", age_data.get("age_25_to_34")),
            ("35-44", age_data.get("age_35_to_44")),
            ("45-54", age_data.get("age_45_to_54")),
            ("55-64", age_data.get("age_55_to_64")),
            ("65+", age_data.get("age_65_plus")),
        ]
        age_bars = [
            {"label": lbl, "value": float(v) * 100.0, "value_label": f"{float(v) * 100.0:.2f}%"}
            for lbl, v in age_map if v is not None
        ]
        if age_bars:
            ap = _render_vertical_bars(
                charts_dir / "ub_age_distribution.png",
                f"Age Distribution - {dom}",
                f"{win_lbl}  |  Desktop & Mobile Web",
                age_bars,
            )
            if ap:
                charts["age_distribution"] = ap

    # 3. Payment Gateways / Outgoing Referrals
    out_refs = payload.get("outgoing_referrals") or []
    if out_refs:
        rows = [
            {
                "label": r.get("domain", "unknown"),
                "value": float(r.get("share") or r.get("visits") or 0),
                "value_label": f"{float(r['share']) * 100.0:.2f}%" if r.get("share") is not None else fmt_compact(r.get("visits")),
                "color": TEAL_ACCENT,
            }
            for r in out_refs[:6]
        ]
        op = _render_ranked_bars(
            charts_dir / "ub_outgoing_referrals.png",
            f"Outgoing Referrals / Payment Links - {dom}",
            f"{win_lbl}  |  Worldwide Outgoing Destinations",
            rows,
            col_header_left="Destination Domain",
            col_header_right="Traffic Share",
        )
        if op:
            charts["outgoing_referrals"] = op

    # 4. Device Distribution
    dp = _render_device_split(payload, charts_dir / "ub_device_distribution.png")
    if dp:
        charts["device_distribution"] = dp

    # 5. Monthly Trajectory (Dynamic Plan Window)
    series = payload.get("monthly_series") or []
    if series:
        dense_series = len(series) >= 11
        def _fmt_bar_v(val: float) -> str:
            if not dense_series:
                return fmt_compact(val)
            if val >= 1_000_000_000:
                return f"{val / 1_000_000_000:.1f}B"
            if val >= 1_000_000:
                return f"{val / 1_000_000:.1f}M"
            if val >= 1_000:
                return f"{val / 1_000:.0f}K"
            return str(int(round(val)))

        m_bars = [
            {
                "label": f"{r['month'][5:]}/{r['month'][2:4]}" if dense_series else _short_month(r["month"]),
                "value": float(r.get("visits") or 0),
                "value_label": _fmt_bar_v(float(r.get("visits") or 0)),
            }
            for r in series
        ]
        peak = payload.get("peak_month") or {}
        foot = f"{win_m}-Month Total: {fmt_compact(payload.get('total_visits_6m'))}"
        if peak.get("month"):
            foot += f"   |   Peak Month: {_short_month(peak['month'])} ({fmt_compact(peak['visits'])})"
        mp = _render_vertical_bars(
            charts_dir / "ub_monthly_trajectory.png",
            f"Monthly Visits Trajectory - {dom}",
            f"{win_lbl}  |  Worldwide Total Visits ({len(series)} Months)",
            m_bars,
            footer=foot,
        )
        if mp:
            charts["monthly_trajectory"] = mp

    # 6. Similar Sites
    sim_sites = payload.get("similar_sites") or []
    if sim_sites:
        rows = [
            {
                "label": s.get("domain", "unknown"),
                "value": float(s.get("affinity") or s.get("similarity_score") or 0) * 100.0,
                "value_label": f"{float(s.get('affinity') or s.get('similarity_score') or 0) * 100.0:.1f}%",
                "color": ROYAL_BLUE,
            }
            for s in sim_sites[:6]
        ]
        sp = _render_ranked_bars(
            charts_dir / "ub_similar_sites.png",
            f"Similar Sites & Mirror Network - {dom}",
            f"Last 3 Months Ending {_short_month(end_m)}  |  Affinity Overlap",
            rows,
            col_header_left="Similar Domain",
            col_header_right="Similarity",
        )
        if sp:
            charts["similar_sites"] = sp

    # 7. Geography (All Traffic)
    geos = payload.get("geo_countries") or []
    if geos:
        rows = [
            {
                "label": g.get("country_name", "Unknown"),
                "value": float(g.get("share_pct") or 0),
                "value_label": f"{float(g.get('share_pct') or 0):.2f}%",
                "color": ROYAL_BLUE,
            }
            for g in geos[:6]
        ]
        gp = _render_ranked_bars(
            charts_dir / "ub_geography.png",
            f"Geography (All Traffic) - {dom}",
            f"{win_lbl}  |  Top Countries by Traffic Share",
            rows,
            col_header_left="Country",
            col_header_right="Traffic Share",
        )
        if gp:
            charts["geography"] = gp

    # 8. Marketing Channels
    chs = payload.get("marketing_channels") or []
    if chs:
        short_ch = {
            "Organic Search": "Org. Search",
            "Paid Search": "Paid Search",
            "Organic Social": "Org. Social",
            "Paid Social": "Paid Social",
            "Display Ads": "Display",
        }
        ch_bars = [
            {
                "label": short_ch.get(c["source_type"], c["source_type"]),
                "value": float(c.get("share_pct") or 0),
                "value_label": f"{float(c.get('share_pct') or 0):.2f}%",
            }
            for c in chs[:10]
        ]
        cp = _render_vertical_bars(
            charts_dir / "ub_marketing_channels.png",
            f"Marketing Channels ({payload.get('marketing_channels_geo', 'India')}) - {dom}",
            f"{win_lbl}  |  Channels Overview (All Traffic)",
            ch_bars,
            footer="Acquisition mix derived from SimilarWeb v5 traffic-channels endpoint",
        )
        if cp:
            charts["marketing_channels"] = cp

    # 9. Incoming Referrals
    in_refs = payload.get("incoming_referrals") or []
    if in_refs:
        rows = [
            {
                "label": r.get("domain", "unknown"),
                "value": float(r.get("share") or r.get("visits") or 0),
                "value_label": f"{float(r['share']) * 100.0:.2f}%" if r.get("share") is not None else fmt_compact(r.get("visits")),
                "color": ROYAL_BLUE,
            }
            for r in in_refs[:6]
        ]
        rp = _render_ranked_bars(
            charts_dir / "ub_incoming_referrals.png",
            f"Incoming Referrals - {dom}",
            f"{win_lbl}  |  Top Referring Domains",
            rows,
            col_header_left="Referring Domain",
            col_header_right="Traffic Share",
        )
        if rp:
            charts["incoming_referrals"] = rp

    # 10. Unique Visitors & Engagement KPI strip
    br = payload.get("bounce_rate")
    br_str = f"{float(br) * 100.0:.2f}%" if br is not None else "NA"
    ppv = payload.get("pages_per_visit")
    ppv_str = f"{float(ppv):.2f}" if ppv is not None else "NA"
    ep = _render_kpi_tiles(
        charts_dir / "ub_engagement_uv.png",
        f"Unique Visitors & Engagement - {dom}",
        f"{win_lbl}  |  Weighted {win_m}-Month Engagement",
        [
            {
                "label": "Avg Monthly Uniq Visitors",
                "value": fmt_compact(payload.get("avg_monthly_unique_visitors")),
                "sub": f"Latest ({payload.get('latest_month')}): {fmt_compact(payload.get('latest_unique_visitors'))}",
                "accent": ROYAL_BLUE,
            },
            {
                "label": "Avg Visit Duration",
                "value": fmt_duration(payload.get("avg_visit_duration_sec")),
                "sub": "mm:ss per visit",
                "accent": TEAL_ACCENT,
            },
            {
                "label": "Pages / Visit",
                "value": ppv_str,
                "sub": "Avg session depth",
                "accent": ROYAL_BLUE,
            },
            {
                "label": "Bounce Rate",
                "value": br_str,
                "sub": "Single-page exit share",
                "accent": AMBER_ACCENT,
            },
        ],
    )
    if ep:
        charts["engagement_uv"] = ep

    return charts
