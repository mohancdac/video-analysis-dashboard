"use client";

import { useState, useMemo, useEffect } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Copy,
  Check,
  Globe,
  BarChart3,
  ShieldAlert,
  TrendingUp,
  Activity,
  Network,
  ArrowUpRight,
  Calendar,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { toast } from "sonner";

export interface Similarweb12ParamRow {
  id: number;
  key: string;
  dimension: string;
  available: boolean;
  summary: string;
  bullets: string[];
}

export interface MonthlySeriesPoint {
  month: string;
  visits: number;
  unique_visitors?: number | null;
  india_visits?: number;
  mobile_visits?: number;
  avg_visit_duration_sec?: number;
  pages_per_visit?: number;
  bounce_rate?: number;
  global_rank?: number | null;
  india_rank?: number | null;
}

export interface Similarweb12ParamsPayload {
  indexed: boolean;
  api_error?: boolean;
  error_type?: string | null;
  queried_domain: string;
  redirected_domain?: string | null;
  resolved_domain: string;
  fallback_type: string;
  resolution_note: string;
  tried_domains?: { domain: string; stage: string; status: string }[];
  window: string;
  window_months?: number;
  start_month?: string;
  end_month?: string;
  rows: Similarweb12ParamRow[];
  raw?: {
    total_visits_6m?: number;
    avg_monthly_visits?: number;
    india_visits_6m?: number;
    india_share_pct?: number;
    mobile_visits_6m?: number;
    desktop_visits_6m?: number;
    mobile_share_pct?: number;
    desktop_share_pct?: number;
    avg_monthly_unique_visitors?: number;
    avg_visit_duration_fmt?: string;
    pages_per_visit?: string;
    bounce_rate_pct?: string;
    global_rank?: string;
    india_rank?: string;
    monthly_series?: MonthlySeriesPoint[];
    age_items?: { bracket: string; share_pct: number }[];
    geo_countries?: { country_name: string; share_pct: number; visits?: number; rank?: number }[];
    marketing_channels_geo?: string;
    marketing_channels?: { source_type: string; share_pct: number; visits?: number }[];
    marketing_channels_monthly?: Record<string, Record<string, number>>;
    payment_gateways_detected?: string[];
    similar_sites?: { domain: string; affinity_pct: number; category?: string; rank?: number | null }[];
    incoming_referrals?: { domain: string; share_pct: number; visits?: number }[];
    outgoing_referrals?: { domain: string; share_pct: number; visits?: number }[];
  };
}

type TimePreset = "1M" | "3M" | "6M" | "12M" | "15M" | "CUSTOM";
type GeoScope = "world" | "in";
type ViewTab = "matrix" | "trends" | "engagement" | "network";

function fmtCompact(n?: number | null): string {
  if (n === undefined || n === null || Number.isNaN(n)) return "NA";
  if (n >= 1_000_000_000) return `${(n / 1_000_000_000).toFixed(2)}B`;
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}K`;
  return `${Math.round(n)}`;
}

function fmtDur(sec?: number | null): string {
  if (sec === undefined || sec === null || sec <= 0) return "NA";
  const s = Math.round(sec);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const r = s % 60;
  return h > 0
    ? `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`
    : `${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
}

export function Similarweb12ParamTable({
  data,
  onInspectDomain,
}: {
  data?: Similarweb12ParamsPayload | null;
  onInspectDomain?: (domain: string) => void;
}) {
  const [copied, setCopied] = useState(false);
  const [timePreset, setTimePreset] = useState<TimePreset>("15M");
  const [geoScope, setGeoScope] = useState<GeoScope>("world");
  const [activeTab, setActiveTab] = useState<ViewTab>("matrix");
  const [customStart, setCustomStart] = useState<string>("");
  const [customEnd, setCustomEnd] = useState<string>("");

  const fullSeries = useMemo(() => {
    const arr = data?.raw?.monthly_series ? [...data.raw.monthly_series] : [];
    return arr.sort((a, b) => a.month.localeCompare(b.month));
  }, [data]);

  useEffect(() => {
    if (fullSeries.length > 0) {
      setCustomStart(fullSeries[0].month);
      setCustomEnd(fullSeries[fullSeries.length - 1].month);
      setTimePreset(fullSeries.length >= 12 ? "15M" : fullSeries.length >= 6 ? "6M" : "3M");
    }
    setGeoScope("world");
    setActiveTab("matrix");
  }, [data?.resolved_domain, data?.queried_domain, fullSeries.length]);

  // Client-side zero-credit dynamic slicer over cached monthly series + monthly channels
  const computed = useMemo(() => {
    if (!data) return null;
    const raw = data.raw || {};
    if (!data.indexed || fullSeries.length === 0) {
      return {
        windowLabel: data.window,
        sliceSeries: [] as MonthlySeriesPoint[],
        rows: data.rows,
        channels: raw.marketing_channels || [],
        mobilePct: raw.mobile_share_pct ?? 0,
        desktopPct: raw.desktop_share_pct ?? 0,
        totalVisits: raw.total_visits_6m ?? 0,
        avgMonthlyVisits: raw.avg_monthly_visits ?? 0,
        avgMonthlyUv: raw.avg_monthly_unique_visitors ?? null,
        avgDurationFmt: raw.avg_visit_duration_fmt || "NA",
        pagesPerVisit: raw.pages_per_visit || "NA",
        bounceRatePct: raw.bounce_rate_pct || "NA",
        momGrowthPct: null as number | null,
      };
    }

    let slice = fullSeries;
    if (timePreset === "1M") slice = fullSeries.slice(-1);
    else if (timePreset === "3M") slice = fullSeries.slice(-3);
    else if (timePreset === "6M") slice = fullSeries.slice(-6);
    else if (timePreset === "12M") slice = fullSeries.slice(-12);
    else if (timePreset === "CUSTOM" && customStart && customEnd) {
      const s = customStart <= customEnd ? customStart : customEnd;
      const e = customStart <= customEnd ? customEnd : customStart;
      const sub = fullSeries.filter((p) => p.month >= s && p.month <= e);
      if (sub.length > 0) slice = sub;
    }

    const scopeIn = geoScope === "in";
    const sMonth = slice[0].month;
    const eMonth = slice[slice.length - 1].month;
    const winLabel = sMonth === eMonth ? sMonth : `${sMonth} to ${eMonth}`;
    const winCount = slice.length;

    let totalV = 0;
    let totalInV = 0;
    let totalWorldV = 0;
    let totalMobV = 0;
    let totalUv = 0;
    let uvMonths = 0;
    let wDur = 0;
    let wPpv = 0;
    let wBr = 0;
    let activeCount = 0;
    let peakMonth = slice[0].month;
    let peakVal = -1;

    slice.forEach((pt) => {
      const wv = Number(pt.visits || 0);
      const iv = Number(pt.india_visits || 0);
      const eff = scopeIn ? iv : wv;
      let mv = Math.min(wv, Number(pt.mobile_visits || 0));
      if (scopeIn && wv > 0) mv = mv * (iv / wv);

      totalV += eff;
      totalInV += iv;
      totalWorldV += wv;
      totalMobV += mv;
      if (eff > 0) activeCount += 1;
      if (eff > peakVal) {
        peakVal = eff;
        peakMonth = pt.month;
      }
      if (pt.unique_visitors !== undefined && pt.unique_visitors !== null && pt.unique_visitors > 0) {
        const uvEff = scopeIn && wv > 0 ? Number(pt.unique_visitors) * (iv / wv) : Number(pt.unique_visitors);
        totalUv += uvEff;
        uvMonths += 1;
      }
      wDur += Number(pt.avg_visit_duration_sec || 0) * wv;
      wPpv += Number(pt.pages_per_visit || 0) * wv;
      wBr += Number(pt.bounce_rate || 0) * wv;
    });

    const latestPt = slice[slice.length - 1];
    const latestEff = scopeIn ? Number(latestPt.india_visits || 0) : Number(latestPt.visits || 0);

    // Month-over-Month change using fullSeries predecessor
    const latestIdxInFull = fullSeries.findIndex((p) => p.month === latestPt.month);
    let momGrowthPct: number | null = null;
    if (latestIdxInFull > 0) {
      const prevPt = fullSeries[latestIdxInFull - 1];
      const prevEff = scopeIn ? Number(prevPt.india_visits || 0) : Number(prevPt.visits || 0);
      if (prevEff > 0) {
        momGrowthPct = Math.round(((latestEff - prevEff) / prevEff) * 1000) / 10;
      }
    }

    const avgMonthly = totalV / (activeCount || winCount || 1);
    const avgUv = uvMonths > 0 ? totalUv / uvMonths : null;
    const latestUvEff =
      latestPt.unique_visitors !== undefined && latestPt.unique_visitors !== null
        ? scopeIn && Number(latestPt.visits || 0) > 0
          ? Number(latestPt.unique_visitors) * (Number(latestPt.india_visits || 0) / Number(latestPt.visits || 1))
          : Number(latestPt.unique_visitors)
        : null;

    const mobPct = totalV > 0 ? Math.min(100, Math.round((totalMobV / totalV) * 10000) / 100) : 0;
    const dskPct = totalV > 0 ? Math.max(0, Math.round((100 - mobPct) * 100) / 100) : 0;
    const inShare = totalWorldV > 0 ? Math.min(100, Math.round((totalInV / totalWorldV) * 10000) / 100) : 0;

    const avgDurSec = totalWorldV > 0 ? wDur / totalWorldV : latestPt.avg_visit_duration_sec || 0;
    const avgDurFmt = fmtDur(avgDurSec);
    const ppvStr = totalWorldV > 0 ? (wPpv / totalWorldV).toFixed(2) : String(latestPt.pages_per_visit ?? "NA");
    const brStr = totalWorldV > 0 ? `${((wBr / totalWorldV) * 100).toFixed(2)}%` : "NA";

    const latestGr = latestPt.global_rank ? `#${Math.round(latestPt.global_rank).toLocaleString()}` : raw.global_rank || "Unranked";
    const latestCr = latestPt.india_rank ? `#${Math.round(latestPt.india_rank).toLocaleString()}` : raw.india_rank || "Unranked";

    // Recompute monthly channels if marketing_channels_monthly is present in cache
    let channels = raw.marketing_channels || [];
    const chMonthly = raw.marketing_channels_monthly;
    const sliceMonths = new Set(slice.map((p) => p.month));
    let channelSliceNote = "";
    if (chMonthly && Object.keys(chMonthly).some((m) => sliceMonths.has(m))) {
      const agg: Record<string, number> = {};
      slice.forEach((p) => {
        const md = chMonthly[p.month];
        if (md) {
          Object.entries(md).forEach(([k, v]) => {
            agg[k] = (agg[k] || 0) + Number(v || 0);
          });
        }
      });
      const grand = Object.values(agg).reduce((a, b) => a + b, 0);
      if (grand > 0) {
        channels = Object.entries(agg)
          .sort((a, b) => b[1] - a[1])
          .map(([source_type, visits]) => ({
            source_type,
            visits: Math.round(visits),
            share_pct: Math.round((visits / grand) * 10000) / 100,
          }));
      }
    } else if (slice.length !== fullSeries.length) {
      channelSliceNote = `Channel mix shown reflects full cached window (${data.window}); fresh queries save per-month channels.`;
    }

    const socialChs = channels.filter((c) => c.source_type.toLowerCase().includes("social"));
    const dispCh = channels.find((c) => c.source_type.toLowerCase().includes("display"));

    const dynamicRows: Similarweb12ParamRow[] = data.rows.map((orig) => {
      if (orig.key === "total_visits") {
        const bullets = [
          `${winCount}-Month Cumulative Visits (${winLabel}, ${scopeIn ? "India" : "Worldwide"}): ${fmtCompact(totalV)} (${Math.round(totalV).toLocaleString()} visits across ${activeCount} active months)`,
          `Monthly Average: ${fmtCompact(avgMonthly)}/mo | Latest (${latestPt.month}): ${fmtCompact(latestEff)}${momGrowthPct !== null ? ` (${momGrowthPct >= 0 ? "+" : ""}${momGrowthPct}% MoM)` : ""}`,
          `India Footprint in Window: ${fmtCompact(totalInV)} visits (${inShare.toFixed(2)}% of global)`,
          `Peak Month: ${peakMonth} (${fmtCompact(peakVal)} visits)`,
        ];
        return { ...orig, dimension: `Total Visits (${winLabel})`, summary: fmtCompact(totalV), bullets };
      }
      if (orig.key === "device_distribution") {
        return {
          ...orig,
          summary: `${mobPct.toFixed(1)}% Mob / ${dskPct.toFixed(1)}% Desk`,
          bullets: [
            `Mobile Web: ${mobPct.toFixed(2)}% (${fmtCompact(totalMobV)} visits)`,
            `Desktop: ${dskPct.toFixed(2)}% (${fmtCompact(Math.max(0, totalV - totalMobV))} visits)`,
            `Dominant Platform: ${mobPct >= dskPct ? "Mobile-first userbase" : "Desktop-weighted userbase"}`,
          ],
        };
      }
      if (orig.key === "monthly_trajectory") {
        const bullets = slice.map((m) => {
          const v = scopeIn ? Number(m.india_visits || 0) : Number(m.visits || 0);
          return `${m.month}: ${fmtCompact(v)} visits (UV: ${fmtCompact(m.unique_visitors)}, India: ${fmtCompact(m.india_visits)})`;
        });
        return {
          ...orig,
          dimension: `Monthly Trajectory (${winCount}M Window / ${activeCount} Active)`,
          summary: `${activeCount}/${winCount} active`,
          bullets,
        };
      }
      if (orig.key === "social_breakdown") {
        const bullets =
          socialChs.length > 0
            ? [
                ...socialChs.map((c) => `${c.source_type}: ${c.share_pct.toFixed(2)}% (${fmtCompact(c.visits)} visits)`),
                "Per-platform social split (YouTube / Facebook / Telegram / Instagram) is Web-UI only.",
              ]
            : [`Social acquisition share near 0% / below threshold (${raw.marketing_channels_geo || "India"}).`];
        return { ...orig, bullets };
      }
      if (orig.key === "marketing_channels") {
        const bullets =
          channels.length > 0
            ? [
                channels.map((c) => `${c.source_type}: ${c.share_pct.toFixed(2)}% (${fmtCompact(c.visits)})`).join(" | "),
                ...(channelSliceNote ? [channelSliceNote] : []),
              ]
            : orig.bullets;
        return { ...orig, bullets };
      }
      if (orig.key === "display_ads") {
        const bullets =
          dispCh && Number(dispCh.visits || 0) > 0
            ? [
                `Display Advertising (${raw.marketing_channels_geo || "India"}): ${dispCh.share_pct.toFixed(2)}% (${fmtCompact(dispCh.visits)} visits).`,
                "Granular Ad Publisher domains are Web-UI / Ad Intelligence only (not exposed in REST tier).",
              ]
            : [`Display Advertising volume near 0% / inactive in ${raw.marketing_channels_geo || "India"} REST data.`];
        return { ...orig, bullets };
      }
      if (orig.key === "engagement_uv") {
        return {
          ...orig,
          summary: `UV ${fmtCompact(avgUv)} | ${brStr} BR`,
          bullets: [
            `Monthly Average Unique Visitors: ${fmtCompact(avgUv)} | Latest (${latestPt.month}): ${fmtCompact(latestUvEff)}`,
            `Avg. Visit Duration: ${avgDurFmt} | Pages / Visit: ${ppvStr} | Bounce Rate: ${brStr}`,
            `Global Rank (${latestPt.month}): ${latestGr} | India Country Rank: ${latestCr}`,
          ],
        };
      }
      return orig;
    });

    return {
      windowLabel: winLabel,
      sliceSeries: slice,
      rows: dynamicRows,
      channels,
      mobilePct: mobPct,
      desktopPct: dskPct,
      totalVisits: totalV,
      avgMonthlyVisits: avgMonthly,
      avgMonthlyUv: avgUv,
      avgDurationFmt: avgDurFmt,
      pagesPerVisit: ppvStr,
      bounceRatePct: brStr,
      momGrowthPct,
    };
  }, [data, fullSeries, timePreset, geoScope, customStart, customEnd]);

  if (!data || !data.rows || data.rows.length === 0 || !computed) {
    return null;
  }

  if (data.api_error) {
    const isCredits = data.error_type === "credits_exhausted";
    return (
      <Card className="bg-white dark:bg-slate-900 border border-rose-200/80 dark:border-rose-900/60 rounded-2xl shadow-xs overflow-hidden">
        <div className="p-6 flex flex-col sm:flex-row sm:items-center gap-4">
          <div className="w-11 h-11 rounded-2xl bg-rose-50 dark:bg-rose-950/60 border border-rose-200/80 dark:border-rose-800/60 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0">
            <ShieldAlert className="w-5 h-5" />
          </div>
          <div className="flex-1 min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                {isCredits ? "SimilarWeb API Quota Exhausted" : "SimilarWeb Telemetry Unavailable"}
              </h4>
              <Badge variant="outline" className="text-[10px] font-semibold bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300 border-rose-200 dark:border-rose-800">
                {isCredits ? "0 Credits Remaining" : "API Error"}
              </Badge>
              {data.window && (
                <Badge variant="outline" className="text-[10px] font-mono bg-slate-50 text-slate-600 dark:bg-slate-800 dark:text-slate-300 border-slate-200 dark:border-slate-700">
                  {data.window}
                </Badge>
              )}
            </div>
            <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
              {isCredits
                ? `Live traffic, audience, and channel metrics for ${data.queried_domain || "this domain"} could not be retrieved because the SimilarWeb API key has 0 remaining data credits. Renew or update the API key in server configuration to resume live lookups.`
                : data.resolution_note || `SimilarWeb REST API returned an error while querying ${data.queried_domain || "this domain"}.`}
            </p>
          </div>
        </div>
      </Card>
    );
  }

  const isWarn = !data.indexed || data.fallback_type !== "exact";
  const raw = data.raw || {};
  const scopeIn = geoScope === "in";

  const handleCopyMatrix = async () => {
    const lines = [
      `SimilarWeb 12-Parameter Userbase Matrix — ${data.resolved_domain || data.queried_domain} (${computed.windowLabel}, ${scopeIn ? "India" : "Worldwide"})`,
      `Notice: ${data.resolution_note}`,
      "",
      "Dimension\tObserved SimilarWeb Data",
      ...computed.rows.map((r) => `${r.dimension}\t${r.bullets.join(" | ")}`),
    ];
    try {
      await navigator.clipboard.writeText(lines.join("\n"));
      setCopied(true);
      toast.success("Copied filtered 12-parameter SimilarWeb table");
      setTimeout(() => setCopied(false), 2000);
    } catch {
      toast.error("Copy failed");
    }
  };

  const renderInlineVisual = (rowKey: string) => {
    if (!data.indexed) return null;

    if (rowKey === "monthly_trajectory" && computed.sliceSeries.length > 0) {
      const vals = computed.sliceSeries.map((m) => (scopeIn ? Number(m.india_visits || 0) : Number(m.visits || 0)));
      const maxV = Math.max(...vals, 1);
      const dense = computed.sliceSeries.length >= 11;
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 overflow-x-auto">
          <div className={`flex items-end ${dense ? "gap-1" : "gap-2"} h-16 px-1 min-w-[360px]`}>
            {computed.sliceSeries.map((m) => {
              const eff = scopeIn ? Number(m.india_visits || 0) : Number(m.visits || 0);
              const pct = Math.max(8, Math.round((eff / maxV) * 100));
              const mLbl = dense ? `${m.month.slice(5)}/${m.month.slice(2, 4)}` : m.month.slice(2);
              return (
                <div key={m.month} className="flex-1 flex flex-col items-center gap-1 min-w-[22px]">
                  <span className={`${dense ? "text-[8px]" : "text-[9px]"} font-mono text-slate-600 dark:text-slate-300 leading-none truncate`}>
                    {fmtCompact(eff)}
                  </span>
                  <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-t h-9 flex items-end overflow-hidden">
                    <div
                      className={`w-full rounded-t transition-all ${scopeIn ? "bg-emerald-500 dark:bg-emerald-400" : "bg-indigo-500 dark:bg-indigo-400"}`}
                      style={{ height: `${pct}%` }}
                    />
                  </div>
                  <span className={`${dense ? "text-[8px]" : "text-[9px]"} text-slate-500 font-mono leading-none`}>{mLbl}</span>
                </div>
              );
            })}
          </div>
        </div>
      );
    }

    if (rowKey === "device_distribution") {
      const mob = computed.mobilePct;
      const dsk = computed.desktopPct;
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-1">
          <div className="flex justify-between text-[10px] font-semibold">
            <span className="text-indigo-600 dark:text-indigo-400">Mobile Web: {mob.toFixed(1)}%</span>
            <span className="text-teal-600 dark:text-teal-400">Desktop: {dsk.toFixed(1)}%</span>
          </div>
          <div className="w-full h-2.5 rounded-full bg-teal-500/80 overflow-hidden flex">
            <div className="h-full bg-indigo-500" style={{ width: `${Math.min(100, mob)}%` }} />
          </div>
        </div>
      );
    }

    if (rowKey === "geography" && raw.geo_countries && raw.geo_countries.length > 0) {
      const topMax = Math.max(...raw.geo_countries.map((g) => g.share_pct || 0), 1);
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-1">
          {raw.geo_countries.slice(0, 5).map((g) => (
            <div key={g.country_name} className="flex items-center gap-2 text-[10px]">
              <span className="w-28 truncate text-slate-700 dark:text-slate-300 font-medium">{g.country_name}</span>
              <div className="flex-1 h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-indigo-500 rounded-full"
                  style={{ width: `${Math.max(4, Math.round(((g.share_pct || 0) / topMax) * 100))}%` }}
                />
              </div>
              <span className="w-12 text-right font-mono font-semibold text-slate-800 dark:text-slate-200">
                {g.share_pct.toFixed(2)}%
              </span>
            </div>
          ))}
        </div>
      );
    }

    if (rowKey === "marketing_channels" && computed.channels.length > 0) {
      const topMax = Math.max(...computed.channels.map((c) => c.share_pct || 0), 1);
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-1">
          {computed.channels.slice(0, 6).map((c) => (
            <div key={c.source_type} className="flex items-center gap-2 text-[10px]">
              <span className="w-28 truncate text-slate-700 dark:text-slate-300 font-medium">{c.source_type}</span>
              <div className="flex-1 h-1.5 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                <div
                  className="h-full bg-blue-500 rounded-full"
                  style={{ width: `${Math.max(3, Math.round(((c.share_pct || 0) / topMax) * 100))}%` }}
                />
              </div>
              <span className="w-12 text-right font-mono font-semibold text-slate-800 dark:text-slate-200">
                {c.share_pct.toFixed(2)}%
              </span>
            </div>
          ))}
        </div>
      );
    }

    if (rowKey === "age_distribution" && raw.age_items && raw.age_items.length > 0) {
      const topMax = Math.max(...raw.age_items.map((a) => a.share_pct || 0), 1);
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 flex items-end gap-2 h-16 px-1">
          {raw.age_items.map((a) => {
            const pct = Math.max(8, Math.round(((a.share_pct || 0) / topMax) * 100));
            return (
              <div key={a.bracket} className="flex-1 flex flex-col items-center gap-1">
                <span className="text-[9px] font-mono text-slate-600 dark:text-slate-300 leading-none">
                  {a.share_pct.toFixed(1)}%
                </span>
                <div className="w-full bg-slate-100 dark:bg-slate-800 rounded-t h-9 flex items-end overflow-hidden">
                  <div className="w-full bg-blue-500 rounded-t" style={{ height: `${pct}%` }} />
                </div>
                <span className="text-[9px] text-slate-500 font-mono leading-none">{a.bracket}</span>
              </div>
            );
          })}
        </div>
      );
    }

    if (rowKey === "similar_sites" && raw.similar_sites && raw.similar_sites.length > 0) {
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 flex flex-wrap gap-1.5">
          {raw.similar_sites.map((s) => (
            <button
              key={s.domain}
              type="button"
              disabled={!onInspectDomain}
              onClick={() => onInspectDomain?.(s.domain)}
              className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border text-[10px] font-mono ${
                onInspectDomain
                  ? "cursor-pointer hover:bg-indigo-100 dark:hover:bg-indigo-900/50"
                  : "cursor-default"
              } bg-indigo-50/70 dark:bg-indigo-950/30 border-indigo-200 dark:border-indigo-800 text-indigo-700 dark:text-indigo-300`}
            >
              <span>{s.domain} ({s.affinity_pct.toFixed(1)}%)</span>
              {onInspectDomain && <ArrowUpRight className="w-3 h-3" />}
            </button>
          ))}
        </div>
      );
    }

    if (rowKey === "engagement_uv") {
      return (
        <div className="mt-2 pt-2 border-t border-slate-100 dark:border-slate-800 grid grid-cols-2 sm:grid-cols-4 gap-2">
          <div className="p-2 rounded bg-slate-50 dark:bg-slate-800/70 border border-slate-200/70 dark:border-slate-700">
            <div className="text-[9px] uppercase text-slate-500 font-semibold">Avg Monthly UV</div>
            <div className="text-xs font-bold font-mono text-slate-900 dark:text-white">
              {fmtCompact(computed.avgMonthlyUv)}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-slate-800/70 border border-slate-200/70 dark:border-slate-700">
            <div className="text-[9px] uppercase text-slate-500 font-semibold">Avg Duration</div>
            <div className="text-xs font-bold font-mono text-slate-900 dark:text-white">
              {computed.avgDurationFmt}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-slate-800/70 border border-slate-200/70 dark:border-slate-700">
            <div className="text-[9px] uppercase text-slate-500 font-semibold">Pages / Visit</div>
            <div className="text-xs font-bold font-mono text-slate-900 dark:text-white">
              {computed.pagesPerVisit}
            </div>
          </div>
          <div className="p-2 rounded bg-slate-50 dark:bg-slate-800/70 border border-slate-200/70 dark:border-slate-700">
            <div className="text-[9px] uppercase text-slate-500 font-semibold">Bounce Rate</div>
            <div className="text-xs font-bold font-mono text-slate-900 dark:text-white">
              {computed.bounceRatePct}
            </div>
          </div>
        </div>
      );
    }

    return null;
  };

  return (
    <Card className="p-4 sm:p-5 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs space-y-4">
      {/* Header Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-indigo-500/10 border border-indigo-500/20 text-indigo-600 dark:text-indigo-400">
            <BarChart3 className="w-4 h-4" />
          </div>
          <div>
            <h4 className="text-sm font-semibold text-slate-900 dark:text-white flex flex-wrap items-center gap-2">
              <span>SimilarWeb Userbase Workbench</span>
              <Badge variant="outline" className="text-[10px] font-mono bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                <Globe className="w-3 h-3 mr-1 text-indigo-500" />
                {data.resolved_domain || data.queried_domain}
              </Badge>
              <Badge variant="outline" className="text-[10px] font-mono bg-blue-500/10 border-blue-500/20 text-blue-600 dark:text-blue-400">
                {computed.windowLabel}
              </Badge>
              {computed.momGrowthPct !== null && (
                <Badge
                  variant="outline"
                  className={`text-[10px] font-mono ${
                    computed.momGrowthPct >= 0
                      ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-700 dark:text-emerald-300"
                      : "bg-rose-500/10 border-rose-500/20 text-rose-700 dark:text-rose-300"
                  }`}
                >
                  MoM: {computed.momGrowthPct >= 0 ? "+" : ""}
                  {computed.momGrowthPct}%
                </Badge>
              )}
            </h4>
            <p className="text-[11px] text-slate-500">
              Synchronized 12-row benchmark + interactive month/country filtering (0 extra API credits)
            </p>
          </div>
        </div>

        <Button
          size="sm"
          variant="outline"
          onClick={handleCopyMatrix}
          className="h-7 text-[11px] gap-1.5 px-2.5 rounded-lg border-slate-200 dark:border-slate-700 cursor-pointer"
        >
          {copied ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3 text-indigo-500" />}
          <span>{copied ? "Copied Matrix" : "Copy 12-Row Table"}</span>
        </Button>
      </div>

      {/* SimilarWeb Interactive Timeframe + Geo Filter Bar (when indexed & monthly series present) */}
      {data.indexed && fullSeries.length > 0 && (
        <div className="p-2.5 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200 dark:border-slate-700 flex flex-wrap items-center justify-between gap-2.5 text-xs">
          {/* Timeframe Pills */}
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-[10px] uppercase tracking-wider font-bold text-slate-400 flex items-center gap-1 mr-1">
              <Calendar className="w-3 h-3" /> Period:
            </span>
            {(["1M", "3M", "6M", "12M", "15M", "CUSTOM"] as TimePreset[]).map((preset) => {
              const labelMap: Record<TimePreset, string> = {
                "1M": "Last Month",
                "3M": "3 Months",
                "6M": "6 Months",
                "12M": "12 Months",
                "15M": "All (15M)",
                CUSTOM: "Custom",
              };
              const disabled =
                (preset === "12M" && fullSeries.length < 7) ||
                (preset === "15M" && fullSeries.length < 13);
              if (disabled) return null;
              const active = timePreset === preset;
              return (
                <button
                  key={preset}
                  type="button"
                  onClick={() => setTimePreset(preset)}
                  className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-all cursor-pointer ${
                    active
                      ? "bg-indigo-600 text-white shadow-2xs"
                      : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
                  }`}
                >
                  {labelMap[preset]}
                </button>
              );
            })}

            {timePreset === "CUSTOM" && (
              <div className="flex items-center gap-1.5 ml-1">
                <select
                  value={customStart}
                  onChange={(e) => setCustomStart(e.target.value)}
                  className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md px-2 py-0.5 text-[11px] font-mono"
                >
                  {fullSeries.map((p) => (
                    <option key={p.month} value={p.month}>{p.month}</option>
                  ))}
                </select>
                <span className="text-slate-400 text-[10px]">to</span>
                <select
                  value={customEnd}
                  onChange={(e) => setCustomEnd(e.target.value)}
                  className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-md px-2 py-0.5 text-[11px] font-mono"
                >
                  {fullSeries.map((p) => (
                    <option key={p.month} value={p.month}>{p.month}</option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Geo Scope Toggle */}
          <div className="flex items-center gap-1 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg p-0.5">
            <button
              type="button"
              onClick={() => setGeoScope("world")}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer transition-all ${
                geoScope === "world" ? "bg-blue-600 text-white" : "text-slate-600 dark:text-slate-400"
              }`}
            >
              🌐 Worldwide
            </button>
            <button
              type="button"
              onClick={() => setGeoScope("in")}
              className={`px-2.5 py-1 rounded-md text-[11px] font-semibold cursor-pointer transition-all ${
                geoScope === "in" ? "bg-emerald-600 text-white" : "text-slate-600 dark:text-slate-400"
              }`}
            >
              🇮🇳 India Only
            </button>
          </div>
        </div>
      )}

      {/* Sub-view Component Tabs */}
      {data.indexed && (
        <div className="flex flex-wrap gap-1.5 border-b border-slate-200 dark:border-slate-800 pb-2">
          {(
            [
              { id: "matrix", label: "12-Parameter Matrix", icon: BarChart3 },
              { id: "trends", label: "Visits, UV & Rank Trends", icon: TrendingUp },
              { id: "engagement", label: "Engagement & Channels", icon: Activity },
              { id: "network", label: "Similar Sites & Referrals", icon: Network },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = activeTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setActiveTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer ${
                  active
                    ? "bg-indigo-50 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800"
                    : "text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{t.label}</span>
              </button>
            );
          })}
        </div>
      )}

      {/* Explicit Resolution / Fallback / Unindexed Notice */}
      <div
        className={`p-3 rounded-xl border text-xs space-y-1.5 ${
          isWarn
            ? "bg-amber-50/80 dark:bg-amber-950/30 border-amber-300 dark:border-amber-800 text-amber-900 dark:text-amber-200"
            : "bg-blue-50/70 dark:bg-blue-950/30 border-blue-200 dark:border-blue-800 text-blue-900 dark:text-blue-200"
        }`}
      >
        <div className="flex items-start gap-2">
          {isWarn ? (
            <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0 mt-0.5" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-blue-600 dark:text-blue-400 shrink-0 mt-0.5" />
          )}
          <div className="space-y-1">
            <p className="leading-relaxed">
              <strong className="uppercase text-[10px] tracking-wider mr-1.5">
                {isWarn ? "Domain Resolution Notice:" : "Snapshot Scope:"}
              </strong>
              {data.resolution_note}
            </p>
            {data.tried_domains && data.tried_domains.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                <span className="text-[10px] font-semibold opacity-75">Cascade:</span>
                {data.tried_domains.map((t, idx) => (
                  <Badge
                    key={`${t.domain}-${idx}`}
                    variant="outline"
                    className={`text-[10px] font-mono ${
                      t.status === "Indexed"
                        ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                        : "bg-slate-200/60 dark:bg-slate-800 border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400"
                    }`}
                  >
                    {t.domain}: {t.status}
                  </Badge>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* TAB 1: 12-Row Matrix (Default or when Unindexed) */}
      {(activeTab === "matrix" || !data.indexed) && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-700">
          <table className="w-full text-xs text-left border-collapse">
            <thead className="bg-[#A5C9EB]/40 dark:bg-slate-800 text-slate-900 dark:text-slate-100 font-semibold border-b border-slate-200 dark:border-slate-700">
              <tr>
                <th className="p-2.5 w-[28%] border-r border-slate-200 dark:border-slate-700">Dimension</th>
                <th className="p-2.5 w-[72%]">
                  Observed SimilarWeb Intelligence ({computed.windowLabel} &bull; {scopeIn ? "India" : "Worldwide"})
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {computed.rows.map((row, idx) => (
                <tr
                  key={row.key}
                  className={idx % 2 === 1 ? "bg-slate-50/70 dark:bg-slate-800/30" : "bg-white dark:bg-slate-900"}
                >
                  <td className="p-3 align-top font-semibold text-slate-800 dark:text-slate-200 bg-slate-100/70 dark:bg-slate-800/60 border-r border-slate-200 dark:border-slate-700">
                    <div className="flex items-start justify-between gap-2">
                      <span>{row.id}. {row.dimension}</span>
                      {!row.available && !data.indexed && (
                        <ShieldAlert className="w-3.5 h-3.5 text-amber-500 shrink-0 mt-0.5" />
                      )}
                    </div>
                  </td>
                  <td className="p-3 align-top text-slate-700 dark:text-slate-300 space-y-1">
                    {row.bullets.map((line, bIdx) => (
                      <div key={bIdx} className="leading-relaxed">
                        {row.bullets.length > 1 ? `• ${line}` : line}
                      </div>
                    ))}
                    {renderInlineVisual(row.key)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* TAB 2: Monthly Visits, Unique Visitors, MoM Growth & Global/India Ranks */}
      {activeTab === "trends" && data.indexed && (
        <div className="space-y-4">
          <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-700">
            <table className="w-full text-xs text-left border-collapse font-mono">
              <thead className="bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-sans font-semibold border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="p-2.5">Month</th>
                  <th className="p-2.5 text-right">{scopeIn ? "India Visits" : "Total Visits"}</th>
                  <th className="p-2.5 text-right">Unique Visitors</th>
                  <th className="p-2.5 text-right">India Visits</th>
                  <th className="p-2.5 text-right">Mobile Share</th>
                  <th className="p-2.5 text-right">Global Rank</th>
                  <th className="p-2.5 text-right">India Rank</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {computed.sliceSeries.map((m, idx) => {
                  const wv = Number(m.visits || 0);
                  const iv = Number(m.india_visits || 0);
                  const mv = Math.min(wv, Number(m.mobile_visits || 0));
                  const mShare = wv > 0 ? `${((mv / wv) * 100).toFixed(1)}%` : "NA";
                  return (
                    <tr key={m.month} className={idx % 2 === 1 ? "bg-slate-50/60 dark:bg-slate-800/30" : ""}>
                      <td className="p-2.5 font-semibold text-slate-900 dark:text-white">{m.month}</td>
                      <td className="p-2.5 text-right font-bold text-indigo-600 dark:text-indigo-400">
                        {fmtCompact(scopeIn ? iv : wv)}
                      </td>
                      <td className="p-2.5 text-right text-slate-700 dark:text-slate-300">
                        {fmtCompact(m.unique_visitors)}
                      </td>
                      <td className="p-2.5 text-right text-emerald-600 dark:text-emerald-400">{fmtCompact(iv)}</td>
                      <td className="p-2.5 text-right text-slate-600 dark:text-slate-400">{mShare}</td>
                      <td className="p-2.5 text-right text-slate-700 dark:text-slate-300">
                        {m.global_rank ? `#${Math.round(m.global_rank).toLocaleString()}` : "Unranked"}
                      </td>
                      <td className="p-2.5 text-right text-slate-700 dark:text-slate-300">
                        {m.india_rank ? `#${Math.round(m.india_rank).toLocaleString()}` : "Unranked"}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 3: Engagement & Channels */}
      {activeTab === "engagement" && data.indexed && (
        <div className="space-y-4">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700">
              <div className="text-[10px] uppercase font-bold text-slate-400">Weighted Duration</div>
              <div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-0.5">{computed.avgDurationFmt}</div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700">
              <div className="text-[10px] uppercase font-bold text-slate-400">Pages / Visit</div>
              <div className="text-lg font-bold font-mono text-slate-900 dark:text-white mt-0.5">{computed.pagesPerVisit}</div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700">
              <div className="text-[10px] uppercase font-bold text-slate-400">Bounce Rate</div>
              <div className="text-lg font-bold font-mono text-amber-600 dark:text-amber-400 mt-0.5">{computed.bounceRatePct}</div>
            </div>
            <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700">
              <div className="text-[10px] uppercase font-bold text-slate-400">Mobile Web Share</div>
              <div className="text-lg font-bold font-mono text-indigo-600 dark:text-indigo-400 mt-0.5">{computed.mobilePct.toFixed(1)}%</div>
            </div>
          </div>

          <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-700">
            <table className="w-full text-xs text-left border-collapse font-mono">
              <thead className="bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-sans font-semibold border-b border-slate-200 dark:border-slate-700">
                <tr>
                  <th className="p-2.5">Month</th>
                  <th className="p-2.5 text-right">Avg Duration</th>
                  <th className="p-2.5 text-right">Pages / Visit</th>
                  <th className="p-2.5 text-right">Bounce Rate</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {computed.sliceSeries.map((m, idx) => (
                  <tr key={m.month} className={idx % 2 === 1 ? "bg-slate-50/60 dark:bg-slate-800/30" : ""}>
                    <td className="p-2.5 font-semibold text-slate-900 dark:text-white">{m.month}</td>
                    <td className="p-2.5 text-right">{fmtDur(m.avg_visit_duration_sec)}</td>
                    <td className="p-2.5 text-right">{m.pages_per_visit ? m.pages_per_visit.toFixed(2) : "NA"}</td>
                    <td className="p-2.5 text-right">
                      {m.bounce_rate !== undefined && m.bounce_rate !== null ? `${(m.bounce_rate * 100).toFixed(2)}%` : "NA"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 4: Similar Sites & Referrals Network */}
      {activeTab === "network" && data.indexed && (
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          {/* Similar Sites */}
          <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/30 space-y-2.5">
            <div className="text-xs font-bold text-slate-800 dark:text-slate-200">
              Similar / Mirror Sites ({raw.similar_sites?.length || 0})
            </div>
            {(raw.similar_sites || []).length === 0 ? (
              <p className="text-[11px] text-slate-500">No high-affinity similar sites returned by SimilarWeb.</p>
            ) : (
              <div className="space-y-2">
                {(raw.similar_sites || []).map((s) => (
                  <div key={s.domain} className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700 flex items-center justify-between gap-2 text-[11px]">
                    <div className="min-w-0">
                      <div className="font-mono font-semibold text-slate-900 dark:text-white truncate">{s.domain}</div>
                      <div className="text-[10px] text-slate-500 truncate">
                        Affinity: {s.affinity_pct.toFixed(1)}% {s.rank ? `| Rank #${s.rank.toLocaleString()}` : ""}
                      </div>
                    </div>
                    {onInspectDomain && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => onInspectDomain(s.domain)}
                        className="h-6 px-2 text-[10px] shrink-0 cursor-pointer"
                      >
                        Inspect
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Incoming Referrals */}
          <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/30 space-y-2.5">
            <div className="text-xs font-bold text-slate-800 dark:text-slate-200">
              Incoming Referrals ({raw.incoming_referrals?.length || 0})
            </div>
            {(raw.incoming_referrals || []).length === 0 ? (
              <p className="text-[11px] text-slate-500">No upstream referring domains returned.</p>
            ) : (
              <div className="space-y-2">
                {(raw.incoming_referrals || []).map((r) => (
                  <div key={r.domain} className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700 flex items-center justify-between gap-2 text-[11px]">
                    <div className="min-w-0">
                      <div className="font-mono font-semibold text-slate-900 dark:text-white truncate">{r.domain}</div>
                      <div className="text-[10px] text-slate-500">Share: {r.share_pct.toFixed(2)}%</div>
                    </div>
                    {onInspectDomain && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => onInspectDomain(r.domain)}
                        className="h-6 px-2 text-[10px] shrink-0 cursor-pointer"
                      >
                        Inspect
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Outgoing Referrals / Payment Gateways */}
          <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-800/30 space-y-2.5">
            <div className="text-xs font-bold text-slate-800 dark:text-slate-200">
              Outgoing / Gateways ({raw.outgoing_referrals?.length || 0})
            </div>
            {(raw.outgoing_referrals || []).length === 0 ? (
              <p className="text-[11px] text-slate-500">No external outgoing referral domains returned.</p>
            ) : (
              <div className="space-y-2">
                {(raw.outgoing_referrals || []).map((r) => {
                  const isPg = (raw.payment_gateways_detected || []).includes(r.domain);
                  return (
                    <div key={r.domain} className="p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700 flex items-center justify-between gap-2 text-[11px]">
                      <div className="min-w-0">
                        <div className="font-mono font-semibold text-slate-900 dark:text-white truncate flex items-center gap-1">
                          <span className="truncate">{r.domain}</span>
                          {isPg && (
                            <Badge variant="outline" className="text-[9px] px-1 py-0 border-amber-400 text-amber-600">
                              PSP
                            </Badge>
                          )}
                        </div>
                        <div className="text-[10px] text-slate-500">Share: {r.share_pct.toFixed(2)}%</div>
                      </div>
                      {onInspectDomain && (
                        <Button
                          size="sm"
                          variant="outline"
                          onClick={() => onInspectDomain(r.domain)}
                          className="h-6 px-2 text-[10px] shrink-0 cursor-pointer"
                        >
                          Inspect
                        </Button>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}
    </Card>
  );
}
