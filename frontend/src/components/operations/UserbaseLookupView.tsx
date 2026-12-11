"use client";

import { useState, useEffect } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  Search,
  Globe,
  Loader2,
  FileText,
  Copy,
  Check,
  Eye,
  CheckCircle2,
  AlertTriangle,
  ArrowRight,
  KeyRound,
  History,
  Trash2,
  Clock,
  RefreshCw
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useRouter } from "next/navigation";
import { Similarweb12ParamTable, Similarweb12ParamsPayload } from "../tabs/Similarweb12ParamTable";
import { PaginationControls } from "@/components/ui/pagination";

interface TrafficSummary {
  monthly_visits: string;
  monthly_visits_raw: number;
  global_rank: string;
  india_rank: string;
  bounce_rate: string;
  pages_per_visit: string;
  avg_duration: string;
  mobile_traffic_share: string;
  desktop_traffic_share: string;
}

interface TrafficSource {
  channel: string;
  share: number;
  color: string;
  description: string;
}

interface GeographyItem {
  country: string;
  code: string;
  flag: string;
  share: number;
  threat_level: string;
}

interface LiveDnsInfo {
  status: string;
  resolved_ips: string[];
  nameservers: string[];
  is_active: boolean;
  hosting_provider: string;
}

interface UserbaseLookupResponse {
  status: string;
  domain: string;
  input_url: string;
  traffic_analysis: {
    telemetry_provider: string;
    provider_badge: string;
    is_live_api: boolean;
    is_active_domain?: boolean;
    is_gambling?: boolean;
    category_label?: string;
    categories?: string[];
    india_share?: number | null;
    setup_notice: string;
    status_message?: string;
    live_dns: LiveDnsInfo;
    traffic_summary: TrafficSummary;
    traffic_sources: TrafficSource[];
    geography: GeographyItem[];
    top_referring_promoters: any[];
    demographics: any;
    similarweb_12_params?: Similarweb12ParamsPayload | null;
  };
  existing_cases: {
    task_id: number;
    complaint_id: string;
    created_at: string;
    target_url: string;
    telegram: string[];
    whatsapp: string[];
  }[];
  total_existing_cases: number;
}

interface LookupHistoryItem {
  id: string;
  queried_domain: string;
  redirected_domain?: string | null;
  resolved_domain: string;
  fallback_type: string;
  indexed: boolean;
  dns_active: boolean;
  hosting_provider: string;
  window: string;
  total_visits_fmt: string;
  latest_visits_fmt: string;
  india_share_pct?: number | null;
  global_rank?: string;
  total_existing_cases?: number;
  looked_up_at: string;
  looked_up_display: string;
}

export function UserbaseLookupView() {
  const router = useRouter();
  const [urlInput, setUrlInput] = useState("");
  const [redirectInput, setRedirectInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<UserbaseLookupResponse | null>(null);
  const [creditsInfo, setCreditsInfo] = useState<{ remaining_credits?: number | null; window?: string } | null>(null);
  const [history, setHistory] = useState<LookupHistoryItem[]>([]);
  const [showHistory, setShowHistory] = useState(true);
  const [historyQuery, setHistoryQuery] = useState("");
  const [historyPage, setHistoryPage] = useState(1);
  const [historyPageSize, setHistoryPageSize] = useState(10);
  const [copiedWord, setCopiedWord] = useState(false);
  const [copiedText, setCopiedText] = useState(false);
  const [showPreview, setShowPreview] = useState(true);
  const [showSetupGuide, setShowSetupGuide] = useState(false);

  const sampleDomains = [
    "parimatchs123.com",
    "reddybet99.org",
    "yesspin06.com",
    "www.lotusbookx247.com",
  ];

  const fetchHistory = async () => {
    try {
      const res = await axios.get<{ status: string; items: LookupHistoryItem[] }>("/api/userbase/history?limit=50");
      if (Array.isArray(res.data?.items)) {
        setHistory(res.data.items);
      }
    } catch {
      // ignore offline
    }
  };

  useEffect(() => {
    fetchHistory();
  }, []);

  useEffect(() => {
    axios
      .get("/api/userbase/credits")
      .then((res) => setCreditsInfo(res.data))
      .catch(() => {});
  }, [data]);

  const handleDeleteHistoryItem = async (id: string) => {
    try {
      await axios.delete(`/api/userbase/history/${encodeURIComponent(id)}`);
      setHistory((prev) => prev.filter((item) => item.id !== id));
      toast.success("Removed from lookup history");
    } catch {
      toast.error("Failed to remove history item");
    }
  };

  const handleClearHistory = async () => {
    try {
      await axios.delete("/api/userbase/history");
      setHistory([]);
      toast.success("Lookup history cleared");
    } catch {
      toast.error("Failed to clear lookup history");
    }
  };

  const handleLookup = async (overrideUrl?: string, overrideRedirect?: string | null) => {
    const target = (overrideUrl || urlInput).trim();
    if (!target) {
      toast.error("Please enter a website URL or domain name");
      return;
    }

    const clean = target.replace(/^https?:\/\//i, "").replace(/^www\./i, "").split("/")[0].split(":")[0];
    if (!clean.includes(".") || clean.endsWith(".")) {
      toast.error(`"${clean}" is not a valid domain. Please enter a valid domain with an extension (e.g. parimatchs123.com).`);
      return;
    }

    setLoading(true);
    try {
      const qs = new URLSearchParams({ url: target });
      const red = overrideRedirect !== undefined ? (overrideRedirect || "").trim() : redirectInput.trim();
      if (red && (!overrideUrl || overrideRedirect !== undefined)) {
        qs.set("redirect_url", red);
      }
      const res = await axios.get<UserbaseLookupResponse>(`/api/userbase/lookup?${qs.toString()}`);
      setData(res.data);
      if (overrideUrl) setUrlInput(overrideUrl);
      if (overrideRedirect !== undefined) setRedirectInput(overrideRedirect || "");
      await fetchHistory();

      const sw12 = res.data.traffic_analysis?.similarweb_12_params;
      if (sw12?.indexed) {
        toast.success(`SimilarWeb ${sw12.window_months || 15}M data loaded for ${sw12.resolved_domain || res.data.domain}`);
      } else if (res.data.traffic_analysis?.live_dns?.is_active) {
        toast.info(`${res.data.domain} resolved via DNS but is unindexed (NA) in SimilarWeb`);
      } else {
        toast.warning(`Domain ${res.data.domain} is NXDOMAIN and unindexed in SimilarWeb`);
      }
    } catch (err: any) {
      console.error("Lookup error:", err);
      toast.error(err.response?.data?.detail || "Failed to analyze domain userbase");
    } finally {
      setLoading(false);
    }
  };

  const escapeHtml = (str: string) =>
    str.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  const getWordHtml = (lookupData: UserbaseLookupResponse) => {
    const t = lookupData.traffic_analysis;
    const sw12 = t.similarweb_12_params;
    const rows = sw12?.rows || [];
    const tableRowsHtml = rows
      .map(
        (r, i) => `
      <tr style="background-color: ${i % 2 === 1 ? "#f8fafc" : "#ffffff"};">
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #0f172a; vertical-align: top; width: 28%;">${escapeHtml(r.dimension)}</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #334155; vertical-align: top; width: 72%;">${r.bullets.map((b) => escapeHtml(b)).join("<br/>")}</td>
      </tr>`
      )
      .join("");

    return `<!DOCTYPE html>
<html>
<head><meta charset="utf-8"><title>Userbase Details (SimilarWeb 12-Parameter Matrix)</title></head>
<body style="font-family: Cambria, Calibri, Arial, sans-serif; font-size: 10.5pt; color: #1f2937;">
<!--StartFragment-->
<div>
  <p style="font-size: 13pt; font-weight: bold; color: #1e3a8a; margin: 0 0 4px 0;">
    Userbase Details — ${escapeHtml(sw12?.resolved_domain || lookupData.domain)}
  </p>
  <p style="font-size: 9.5pt; color: #475569; margin: 0 0 8px 0;">
    <strong>Snapshot Window:</strong> ${escapeHtml(sw12?.window || "6 Months")} &nbsp;|&nbsp; <strong>Resolution Notice:</strong> ${escapeHtml(sw12?.resolution_note || t.telemetry_provider)}
  </p>
  <table border="1" cellpadding="6" cellspacing="0" style="width: 100%; border-collapse: collapse; border: 1px solid #cbd5e1;">
    <thead>
      <tr style="background-color: #a5c9eb;">
        <th style="border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left;">Dimension</th>
        <th style="border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left;">Observed SimilarWeb Intelligence (${escapeHtml(sw12?.window || "6M")})</th>
      </tr>
    </thead>
    <tbody>${tableRowsHtml}</tbody>
  </table>
</div>
<!--EndFragment-->
</body>
</html>`;
  };

  const getPlainText = (lookupData: UserbaseLookupResponse) => {
    const t = lookupData.traffic_analysis;
    const sw12 = t.similarweb_12_params;
    const lines = [
      `Userbase Details — ${sw12?.resolved_domain || lookupData.domain} (${sw12?.window || "6M"})`,
      `Notice: ${sw12?.resolution_note || t.status_message || t.telemetry_provider}`,
      `DNS Status: ${t.live_dns?.is_active ? `Active (${t.live_dns.hosting_provider})` : "NXDOMAIN / Inactive"}`,
      "",
      ...(sw12?.rows || []).map((r) => `${r.id}. ${r.dimension}:\n   - ${r.bullets.join("\n   - ")}`),
    ];
    return lines.join("\r\n");
  };

  const handleCopyWordTable = async () => {
    if (!data) return;
    const htmlContent = getWordHtml(data);
    const plainText = getPlainText(data);
    let copied = false;

    if (typeof window !== "undefined" && navigator.clipboard && window.ClipboardItem) {
      try {
        await navigator.clipboard.write([
          new ClipboardItem({
            "text/html": new Blob([htmlContent], { type: "text/html" }),
            "text/plain": new Blob([plainText], { type: "text/plain" }),
          }),
        ]);
        copied = true;
      } catch {
        // fallback below
      }
    }
    if (!copied && typeof navigator !== "undefined" && navigator.clipboard) {
      await navigator.clipboard.writeText(plainText);
    }
    setCopiedWord(true);
    toast.success("Copied 12-parameter Userbase matrix for DOCX report!");
    setTimeout(() => setCopiedWord(false), 2500);
  };

  const handleCopyPlainText = async () => {
    if (!data) return;
    await navigator.clipboard.writeText(getPlainText(data));
    setCopiedText(true);
    toast.success("12-parameter text summary copied to clipboard!");
    setTimeout(() => setCopiedText(false), 2500);
  };

  const sw12 = data?.traffic_analysis?.similarweb_12_params;
  const isIndexed = Boolean(sw12?.indexed);

  return (
    <div className="space-y-6 font-sans max-w-6xl mx-auto">
      {/* 1. Header Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs">
        <div className="flex flex-col lg:flex-row justify-between items-start gap-4">
          <div className="min-w-0 space-y-2">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
                <Globe className="w-5 h-5" />
              </span>
              <h2 className="text-xl font-bold text-slate-900 dark:text-white">
                Instant Userbase &amp; Traffic Intelligence
              </h2>
              <Badge variant="outline" className="bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800 text-[10px] font-semibold">
                SimilarWeb Full Window (15M) + Live DNS
              </Badge>
              {creditsInfo && typeof creditsInfo.remaining_credits === "number" && (
                <Badge
                  variant="outline"
                  className={`text-[10px] font-mono font-semibold ${
                    creditsInfo.remaining_credits <= 0
                      ? "bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300 border-rose-200 dark:border-rose-800"
                      : "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800"
                  }`}
                >
                  Credits Left: {creditsInfo.remaining_credits.toLocaleString()} ({creditsInfo.window})
                </Badge>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 max-w-2xl leading-relaxed">
              Query the full SimilarWeb snapshot window ({creditsInfo?.window || "15-month window"}) 12-parameter audience matrix directly with automatic subdomain-root &amp; redirect fallback and disk caching.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <Button
              size="sm"
              variant="outline"
              onClick={() => setShowHistory(!showHistory)}
              className="text-xs font-medium gap-1.5 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer"
            >
              <History className="w-3.5 h-3.5 text-blue-600" />
              <span>{showHistory ? `Hide History (${history.length})` : `History (${history.length})`}</span>
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => setShowSetupGuide(!showSetupGuide)}
              className="text-xs font-medium gap-1.5 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer"
            >
              <KeyRound className="w-3.5 h-3.5 text-indigo-600" />
              <span>{showSetupGuide ? "Hide API Info" : "SimilarWeb API Scope"}</span>
            </Button>
          </div>
        </div>

        {/* SimilarWeb Scope & Caching Details */}
        {showSetupGuide && (
          <div className="mt-4 p-4 bg-indigo-50/60 dark:bg-indigo-950/30 border border-indigo-200 dark:border-indigo-900 rounded-xl text-xs space-y-1.5 text-slate-700 dark:text-slate-300">
            <div className="flex items-center gap-2 font-bold text-indigo-900 dark:text-indigo-200">
              <KeyRound className="w-4 h-4 text-indigo-600" />
              <span>SimilarWeb Enterprise REST API (v5/v4/v1) + Cloudflare 1.1.1.1 DoH DNS</span>
            </div>
            <ul className="list-disc list-inside space-y-1 text-[11px] text-slate-600 dark:text-slate-400">
              <li>Uses the full plan snapshot interval automatically from <code>/capabilities</code> ({creditsInfo?.window || "2025-09 to 2026-11"}).</li>
              <li>Both indexed results and HTTP 404 unindexed responses are cached under <code>cache/similarweb/</code> — repeat lookups consume <strong>0</strong> Data Credits.</li>
              <li>Unindexed domains strictly report <strong>NA</strong> instead of fabricated estimates.</li>
            </ul>
          </div>
        )}

        {/* Search Input Bar */}
        <div className="mt-5 grid grid-cols-1 md:grid-cols-12 gap-2.5">
          <div className="relative md:col-span-6">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
            <input
              type="text"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleLookup()}
              placeholder="Primary website URL or domain (e.g. parimatchs123.com)..."
              className="w-full bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl h-10 pl-10 pr-4 text-xs font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all"
            />
          </div>
          <div className="relative md:col-span-4">
            <input
              type="text"
              value={redirectInput}
              onChange={(e) => setRedirectInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleLookup()}
              placeholder="Redirected domain fallback (optional)..."
              className="w-full bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl h-10 px-3.5 text-xs font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all"
            />
          </div>
          <Button
            onClick={() => handleLookup()}
            disabled={loading}
            className="md:col-span-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs px-4 h-10 rounded-xl shadow-xs cursor-pointer gap-2"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Analyzing...</span>
              </>
            ) : (
              <>
                <Globe className="w-4 h-4" />
                <span>Analyze</span>
              </>
            )}
          </Button>
        </div>

        {/* Quick Sample Chips */}
        <div className="mt-3 flex items-center gap-2 flex-wrap">
          <span className="text-[11px] font-medium text-slate-400">Quick Try:</span>
          {sampleDomains.map((d) => (
            <button
              key={d}
              onClick={() => handleLookup(d)}
              className="text-[11px] font-mono px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
            >
              {d}
            </button>
          ))}
        </div>
      </div>

      {/* Lookup History Panel (Persisted, 0 credits to reload) */}
      {showHistory && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <History className="w-4 h-4 text-blue-600 dark:text-blue-400" />
              <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                URL Lookup History ({history.length})
              </h3>
              <Badge variant="outline" className="text-[10px] font-mono bg-emerald-500/10 border-emerald-500/20 text-emerald-700 dark:text-emerald-300">
                0 Credits on Reload
              </Badge>
            </div>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={historyQuery}
                onChange={(e) => setHistoryQuery(e.target.value)}
                placeholder="Filter history..."
                className="bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 rounded-lg px-2.5 py-1 text-[11px] font-mono w-40 focus:outline-hidden"
              />
              {history.length > 0 && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={handleClearHistory}
                  className="h-7 text-[11px] text-rose-600 border-rose-200 hover:bg-rose-50 dark:border-rose-900 dark:hover:bg-rose-950/40 cursor-pointer gap-1"
                >
                  <Trash2 className="w-3 h-3" />
                  <span>Clear All</span>
                </Button>
              )}
            </div>
          </div>

          {history.length === 0 ? (
            <p className="text-xs text-slate-500 py-2">
              No saved domain lookups yet. Search any website above to record it here automatically.
            </p>
          ) : (() => {
            const filteredHistory = history.filter(
              (h) =>
                !historyQuery.trim() ||
                h.queried_domain.includes(historyQuery.trim().toLowerCase()) ||
                h.resolved_domain.includes(historyQuery.trim().toLowerCase())
            );
            const hTotalPages = Math.max(1, Math.ceil(filteredHistory.length / historyPageSize));
            const hSafePage = Math.min(historyPage, hTotalPages);
            const pagedHistory = filteredHistory.slice(
              (hSafePage - 1) * historyPageSize,
              hSafePage * historyPageSize
            );
            return (
            <div className="space-y-3">
            <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
              <table className="w-full text-xs text-left border-collapse">
                <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-600 dark:text-slate-300 font-semibold border-b border-slate-200 dark:border-slate-700">
                  <tr>
                    <th className="p-2.5">Target / Resolved Domain</th>
                    <th className="p-2.5">Status</th>
                    <th className="p-2.5">Total Visits</th>
                    <th className="p-2.5">India Share</th>
                    <th className="p-2.5">Searched At</th>
                    <th className="p-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {pagedHistory.map((item) => (
                      <tr key={item.id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40">
                        <td className="p-2.5 font-mono">
                          <button
                            type="button"
                            onClick={() => handleLookup(item.queried_domain, item.redirected_domain ?? null)}
                            className="font-semibold text-blue-600 dark:text-blue-400 hover:underline text-left cursor-pointer"
                          >
                            {item.queried_domain}
                          </button>
                          {item.resolved_domain && item.resolved_domain !== item.queried_domain && (
                            <span className="text-[10px] text-amber-600 dark:text-amber-400 block">
                              &rarr; {item.resolved_domain} ({item.fallback_type})
                            </span>
                          )}
                        </td>
                        <td className="p-2.5">
                          <Badge
                            variant="outline"
                            className={`text-[10px] ${
                              item.indexed
                                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-700 dark:text-emerald-300"
                                : "bg-amber-500/10 border-amber-500/30 text-amber-700 dark:text-amber-300"
                            }`}
                          >
                            {item.indexed ? "Indexed" : "NA / Unindexed"}
                          </Badge>
                        </td>
                        <td className="p-2.5 font-mono font-semibold text-slate-800 dark:text-slate-200">
                          {item.total_visits_fmt || "NA"}
                        </td>
                        <td className="p-2.5 font-mono text-emerald-600 dark:text-emerald-400">
                          {typeof item.india_share_pct === "number" ? `${item.india_share_pct.toFixed(1)}%` : "NA"}
                        </td>
                        <td className="p-2.5 text-[11px] text-slate-500 whitespace-nowrap">
                          <span className="inline-flex items-center gap-1">
                            <Clock className="w-3 h-3" />
                            {item.looked_up_display}
                          </span>
                        </td>
                        <td className="p-2.5 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => handleLookup(item.queried_domain, item.redirected_domain ?? null)}
                              className="h-6 px-2 text-[10px] font-semibold cursor-pointer"
                            >
                              Load
                            </Button>
                            <button
                              type="button"
                              onClick={() => handleDeleteHistoryItem(item.id)}
                              className="p-1 text-slate-400 hover:text-rose-600 cursor-pointer"
                              title="Delete history entry"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                </tbody>
              </table>
            </div>
            <PaginationControls
              currentPage={hSafePage}
              totalItems={filteredHistory.length}
              pageSize={historyPageSize}
              onPageChange={setHistoryPage}
              onPageSizeChange={(s) => { setHistoryPageSize(s); setHistoryPage(1); }}
              pageSizeOptions={[10, 25, 50]}
              itemLabel="lookups"
            />
            </div>
            );
          })()}
        </div>
      )}

      {/* 2. Results Section */}
      {data && (() => {
        const sw12 = data.traffic_analysis?.similarweb_12_params;
        const isApiError = Boolean(sw12?.api_error);
        const isCreditsExhausted = sw12?.error_type === "credits_exhausted";
        return (
        <div className="space-y-6">
          {/* Action Row & Live Telemetry Bar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div>
                <div className="flex items-center gap-2 flex-wrap">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-white font-mono">
                    {data.domain}
                  </h3>
                  <Badge
                    variant="outline"
                    className={`text-[10px] font-semibold ${
                      isIndexed
                        ? "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-800"
                        : isApiError
                        ? "bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300 border-rose-200 dark:border-rose-800"
                        : "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border-amber-200 dark:border-amber-800"
                    }`}
                  >
                    {data.traffic_analysis.provider_badge}
                  </Badge>
                  {data.traffic_analysis.live_dns?.is_active ? (
                    <Badge variant="outline" className="bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800 text-[10px] font-semibold">
                      ● DNS Active
                    </Badge>
                  ) : (
                    <Badge variant="outline" className="bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300 border-rose-200 dark:border-rose-800 text-[10px] font-semibold">
                      ● NXDOMAIN (Inactive)
                    </Badge>
                  )}
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Source: {data.traffic_analysis.telemetry_provider}
                </p>
                {!data.traffic_analysis.live_dns?.is_active && (
                  <div className="mt-2.5 p-3 bg-rose-50/80 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900 rounded-xl flex items-start gap-2.5 text-xs text-rose-800 dark:text-rose-200">
                    <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
                    <div>
                      <span className="font-bold block">Domain Does Not Resolve (NXDOMAIN)</span>
                      <span>No active DNS A-records or authoritative nameservers found for {data.domain}.</span>
                    </div>
                  </div>
                )}
              </div>

              {/* Action Buttons */}
              {isApiError ? (
                <div className="flex items-center gap-2 flex-wrap">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => handleLookup(data.domain)}
                    disabled={loading}
                    className="text-xs font-semibold gap-1.5 px-3 py-2 rounded-xl cursor-pointer border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                  >
                    <RefreshCw className={`w-3.5 h-3.5 text-blue-600 ${loading ? "animate-spin" : ""}`} />
                    <span>Retry</span>
                  </Button>
                  {history.length > 0 && (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setShowHistory(true)}
                      className="text-xs font-semibold gap-1.5 px-3 py-2 rounded-xl cursor-pointer border-emerald-200 dark:border-emerald-800 bg-emerald-50/60 dark:bg-emerald-950/30 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-100/70 dark:hover:bg-emerald-900/40"
                    >
                      <History className="w-3.5 h-3.5" />
                      <span>Cached History ({history.length})</span>
                    </Button>
                  )}
                </div>
              ) : (
              <div className="flex items-center gap-2.5 flex-wrap">
                <Button
                  size="sm"
                  onClick={handleCopyWordTable}
                  className="bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs gap-1.5 px-4 py-2 rounded-xl shadow-xs cursor-pointer transition-all active:scale-95"
                >
                  {copiedWord ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-200" />
                      <span>Copied 12-Row Table!</span>
                    </>
                  ) : (
                    <>
                      <FileText className="w-3.5 h-3.5 text-blue-100" />
                      <span>Copy 12-Row for DOCX</span>
                    </>
                  )}
                </Button>

                <Button
                  size="sm"
                  variant="outline"
                  onClick={handleCopyPlainText}
                  className="text-xs font-medium gap-1.5 px-3 py-2 rounded-xl cursor-pointer border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                >
                  {copiedText ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-600" />
                      <span>Text Copied!</span>
                    </>
                  ) : (
                    <>
                      <Copy className="w-3.5 h-3.5" />
                      <span>Copy as Text</span>
                    </>
                  )}
                </Button>

                <Button
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowPreview(!showPreview)}
                  className="text-xs font-medium gap-1 px-2.5 py-2 text-slate-600 dark:text-slate-400 cursor-pointer"
                >
                  <Eye className="w-3.5 h-3.5 text-blue-500" />
                  <span>{showPreview ? "Hide Matrix" : "Show Matrix"}</span>
                </Button>
              </div>
              )}
            </div>

            {/* Live DNS Telemetry Details */}
            {data.traffic_analysis.live_dns && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/70 dark:border-slate-700/70 text-xs font-mono">
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block font-sans">Hosting &amp; Proxy Infrastructure</span>
                  <span className="text-slate-800 dark:text-slate-200 font-semibold">{data.traffic_analysis.live_dns.hosting_provider}</span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block font-sans">Resolved IP Addresses</span>
                  <span className="text-slate-800 dark:text-slate-200 truncate block" title={data.traffic_analysis.live_dns.resolved_ips.join(", ") || "None"}>
                    {data.traffic_analysis.live_dns.resolved_ips.slice(0, 2).join(", ") || "No A Records"}
                  </span>
                </div>
                <div>
                  <span className="text-[10px] uppercase font-bold text-slate-400 block font-sans">Primary Authoritative NS</span>
                  <span className="text-slate-800 dark:text-slate-200 truncate block" title={data.traffic_analysis.live_dns.nameservers.join(", ") || "None"}>
                    {data.traffic_analysis.live_dns.nameservers[0] || "Unknown"}
                  </span>
                </div>
              </div>
            )}

            {/* Existing Cases Link Banner */}
            {data.total_existing_cases > 0 && (
              <div className="p-3 bg-blue-50/70 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900 rounded-xl flex items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-blue-600 shrink-0" />
                  <span className="text-blue-900 dark:text-blue-200">
                    Found <strong>{data.total_existing_cases}</strong> existing investigation case(s) matching this domain.
                  </span>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => router.push(`/?task=${data.existing_cases[0].task_id}&tab=affiliate_radar`)}
                  className="h-7 text-[11px] font-semibold gap-1 px-2.5 rounded-lg border-blue-300 dark:border-blue-800 text-blue-700 dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-blue-900/40 cursor-pointer shrink-0"
                >
                  <span>Open Case #{data.existing_cases[0].task_id}</span>
                  <ArrowRight className="w-3 h-3" />
                </Button>
              </div>
            )}
            {/* Unified API Error / Quota Exhausted Notice inside Result Card */}
            {isApiError && (
              <div className="rounded-xl border border-rose-200/80 dark:border-rose-900/60 bg-rose-50/50 dark:bg-rose-950/25 p-4 flex flex-col sm:flex-row sm:items-start gap-3.5">
                <div className="w-9 h-9 rounded-xl bg-rose-100/80 dark:bg-rose-950/70 border border-rose-200 dark:border-rose-800/60 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0">
                  <AlertTriangle className="w-4 h-4" />
                </div>
                <div className="flex-1 min-w-0 space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                      {isCreditsExhausted ? "SimilarWeb API Quota Exhausted" : "SimilarWeb Telemetry Unavailable"}
                    </h4>
                    <Badge variant="outline" className="text-[10px] font-semibold bg-white/80 dark:bg-rose-950/60 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800">
                      {isCreditsExhausted ? "0 Credits Remaining" : "API Error"}
                    </Badge>
                    {sw12?.window && (
                      <Badge variant="outline" className="text-[10px] font-mono bg-white/80 dark:bg-slate-900 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700">
                        {sw12.window}
                      </Badge>
                    )}
                  </div>
                  <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                    {isCreditsExhausted
                      ? `Live traffic, audience demographics, and marketing channel metrics for ${data.domain} could not be retrieved because the SimilarWeb REST API account has 0 remaining data credits. Live DNS resolution above remains active.`
                      : sw12?.resolution_note || `SimilarWeb REST API returned an error while querying ${data.domain}.`}
                  </p>
                  <div className="pt-0.5 flex flex-wrap items-center gap-2 text-[11px] text-slate-500 dark:text-slate-400">
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg bg-white/80 dark:bg-slate-900/70 border border-slate-200/80 dark:border-slate-700/70">
                      <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                      Live DNS Active
                    </span>
                    <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-lg bg-white/80 dark:bg-slate-900/70 border border-slate-200/80 dark:border-slate-700/70">
                      {isCreditsExhausted
                        ? "Action: Renew or update the SimilarWeb API key in server configuration"
                        : "Action: Retry lookup or verify SimilarWeb API connectivity"}
                    </span>
                    {history.length > 0 && (
                      <button
                        type="button"
                        onClick={() => setShowHistory(true)}
                        className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-700 dark:text-emerald-300 border border-emerald-200/80 dark:border-emerald-800/60 font-semibold hover:bg-emerald-100/80 transition-colors cursor-pointer"
                      >
                        <History className="w-3 h-3" />
                        <span>Open Cached History (0 Credits)</span>
                      </button>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>

          {/* 3. Four Key Metrics Cards + 12-Parameter Matrix (shown when not an API error) */}
          {!isApiError && (
            <>
              {/* Four Key Metrics Cards (100% SimilarWeb Truthful — NA when unindexed) */}
              <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
                  <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">
                    {isIndexed ? "Latest Month Visits" : "SimilarWeb Visits"}
                  </span>
                  <div className="text-2xl font-bold text-slate-900 dark:text-white font-mono mt-1">
                    {isIndexed ? data.traffic_analysis.traffic_summary.monthly_visits : "NA"}
                  </div>
                  <span className="text-[11px] text-slate-500">
                    Global Rank: {data.traffic_analysis.traffic_summary.global_rank}
                  </span>
                </Card>

                <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
                  <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">India Audience Share</span>
                  <div className="text-2xl font-bold text-emerald-600 dark:text-emerald-400 font-mono mt-1">
                    {isIndexed && typeof data.traffic_analysis.india_share === "number"
                      ? `${data.traffic_analysis.india_share}%`
                      : "NA"}
                  </div>
                  <span className="text-[11px] text-slate-500 truncate block">
                    {isIndexed ? data.traffic_analysis.traffic_summary.india_rank : "Unindexed in SimilarWeb"}
                  </span>
                </Card>

                <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
                  <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">Primary Access Device</span>
                  <div className="text-2xl font-bold text-slate-900 dark:text-white font-mono mt-1">
                    {isIndexed ? `${data.traffic_analysis.traffic_summary.mobile_traffic_share} Mob` : "NA"}
                  </div>
                  <span className="text-[11px] text-slate-500">
                    {isIndexed ? `${data.traffic_analysis.traffic_summary.desktop_traffic_share} Desktop` : "No device split reported"}
                  </span>
                </Card>

                <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
                  <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">Primary Traffic Channel</span>
                  <div className="text-2xl font-bold text-blue-600 dark:text-blue-400 font-mono mt-1">
                    {isIndexed && data.traffic_analysis.traffic_sources[0]
                      ? `${data.traffic_analysis.traffic_sources[0].share}%`
                      : "NA"}
                  </div>
                  <span className="text-[11px] text-slate-500 truncate block">
                    {isIndexed && data.traffic_analysis.traffic_sources[0]
                      ? data.traffic_analysis.traffic_sources[0].channel
                      : "No channel mix reported"}
                  </span>
                </Card>
              </div>

              {/* 4. Unified 12-Parameter SimilarWeb Matrix */}
              {showPreview && (
                <Similarweb12ParamTable
                  data={data.traffic_analysis.similarweb_12_params}
                  onInspectDomain={(dom) => handleLookup(dom)}
                />
              )}
            </>
          )}
        </div>
        );
      })()}
    </div>
  );
}
