"""
scripts/fetch_top10_similarweb.py

Fetches live Similarweb intelligence (Oct 2026) for the top 10 target gaming/betting
domains from the database (plus lotusbookx247.com), caches every response under
cache/similarweb/, and writes consolidated exports under exports/.
"""

import json
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from engine.similarweb_client import fetch_domain_intelligence, get_remaining_credits
from engine.affiliate_radar import _format_sw_visits, _format_sw_duration

TOP_DOMAINS = [
    ("cricway.online", 37),
    ("kixo9.com", 22),
    ("puntit-cricket.com", 15),
    ("fairplay51.vip", 9),
    ("parimatchs123.com", 8),
    ("dmfirst0.com", 7),
    ("tiger365.pro", 6),
    ("goodluckdhani.cc", 6),
    ("rajalucky.in", 6),
    ("indoplay.io", 5),
    ("lotusbookx247.com", 1),
]


def main():
    credits_start = get_remaining_credits()
    print(f"Starting Similarweb Data Credits: {credits_start}")

    results = []
    for domain, task_count in TOP_DOMAINS:
        print(f"Fetching {domain} (DB tasks: {task_count})...")
        data = fetch_domain_intelligence(domain)
        if not data:
            print(f"  -> Failed / No API key")
            continue
        data["db_task_count"] = task_count
        results.append(data)
        if data.get("indexed"):
            print(
                f"  -> Visits: {_format_sw_visits(data.get('visits', 0))} | "
                f"Rank: #{data.get('global_rank')} | "
                f"India: {data.get('india_share_pct')}% | "
                f"Mobile: {data.get('mobile_share_pct')}%"
            )
        else:
            print(f"  -> Not indexed in Similarweb (insufficient web traffic)")

    credits_end = get_remaining_credits()
    print(f"\nRemaining Similarweb Data Credits: {credits_end} (Used in this run: {(credits_start or 0) - (credits_end or 0)})")

    exports_dir = BASE_DIR / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    json_out = exports_dir / "top10_similarweb_intelligence.json"
    json_out.write_text(json.dumps(results, indent=2), encoding="utf-8")

    # Generate concise Markdown summary report
    lines = [
        "# Top Target Websites — Live Similarweb Intelligence Report (Oct 2026)",
        "",
        f"**Credits Remaining:** `{credits_end}` | **Cached Under:** `cache/similarweb/`",
        "",
        "| # | Target Domain | DB Cases | Monthly Visits | Global Rank | India Share | Mobile % | Avg Duration | Bounce Rate |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for idx, r in enumerate(results, 1):
        dom = r["domain"]
        cnt = r.get("db_task_count", 0)
        if not r.get("indexed"):
            lines.append(f"| {idx} | `{dom}` | {cnt} | Unindexed (< Threshold) | N/A | N/A | N/A | N/A | N/A |")
            continue
        visits = _format_sw_visits(float(r.get("visits") or 0))
        rank = f"#{int(r['global_rank']):,}" if r.get("global_rank") else "Unranked"
        in_share = f"{r.get('india_share_pct', 0)}%"
        mob = f"{r.get('mobile_share_pct', 0)}%"
        dur = _format_sw_duration(r.get("avg_visit_duration_sec"))
        bounce = f"{round(float(r['bounce_rate']) * 100, 1)}%" if r.get("bounce_rate") is not None else "N/A"
        lines.append(f"| {idx} | `{dom}` | {cnt} | **{visits}** | {rank} | {in_share} | {mob} | {dur} | {bounce} |")

    lines.extend(["", "## Detailed Acquisition, Referrals & Similar Sites (Indexed Domains)", ""])
    for r in results:
        if not r.get("indexed"):
            continue
        lines.append(f"### `{r['domain']}`")
        # Channels
        ch_list = r.get("traffic_channels") or []
        ch_tot = sum(float(c.get("visits") or 0) for c in ch_list)
        if ch_list:
            ch_str = ", ".join(
                f"**{c['source_type']}**: {round(float(c['visits'])/ch_tot*100, 1)}% ({_format_sw_visits(float(c['visits']))})"
                for c in sorted(ch_list, key=lambda x: float(x.get("visits") or 0), reverse=True)
                if ch_tot > 0
            )
            lines.append(f"- **Marketing Channels:** {ch_str}")
        # Incoming referrals
        inc = r.get("incoming_referrals") or []
        if inc:
            inc_str = ", ".join(f"`{x['domain']}` ({round(float(x.get('share', 0))*100, 1)}%)" for x in inc)
            lines.append(f"- **Incoming Referrals:** {inc_str}")
        # Outgoing referrals
        out = r.get("outgoing_referrals") or []
        if out:
            out_str = ", ".join(f"`{x['domain']}` ({round(float(x.get('share', 0))*100, 1)}%)" for x in out)
            lines.append(f"- **Outgoing Destinations:** {out_str}")
        # Similar sites
        sim = r.get("similar_sites") or []
        if sim:
            sim_str = ", ".join(f"`{x['domain']}` ({x.get('category', 'N/A')})" for x in sim)
            lines.append(f"- **Similar Sites:** {sim_str}")
        lines.append("")

    md_out = exports_dir / "top10_similarweb_report.md"
    md_out.write_text("\n".join(lines), encoding="utf-8")
    print(f"Saved JSON to {json_out}")
    print(f"Saved Report to {md_out}")


if __name__ == "__main__":
    main()
