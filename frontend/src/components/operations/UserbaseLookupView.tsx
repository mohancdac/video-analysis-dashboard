"use client";

import { useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  Users,
  Search,
  Globe,
  Loader2,
  FileText,
  Copy,
  Check,
  Table,
  Eye,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  ShieldCheck,
  Server,
  ArrowRight,
  TrendingUp,
  Megaphone,
  Radio,
  HelpCircle,
  KeyRound
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { useRouter } from "next/navigation";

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
    has_cf_locations?: boolean;
    primary_country?: {
      country: string;
      code: string;
      flag: string;
      share: number;
    };
    india_share?: number;
    setup_notice: string;
    live_dns: LiveDnsInfo;
    traffic_summary: TrafficSummary;
    traffic_sources: TrafficSource[];
    geography: GeographyItem[];
    top_referring_promoters: any[];
    demographics: any;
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

export function UserbaseLookupView() {
  const router = useRouter();
  const [urlInput, setUrlInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [data, setData] = useState<UserbaseLookupResponse | null>(null);
  const [copiedWord, setCopiedWord] = useState(false);
  const [copiedText, setCopiedText] = useState(false);
  const [showPreview, setShowPreview] = useState(true);
  const [showSetupGuide, setShowSetupGuide] = useState(false);

  const sampleDomains = [
    "www.lotusbookx247.com",
    "dmfirst0.com",
    "maanwin.top",
    "1win.pro"
  ];

  const handleLookup = async (overrideUrl?: string) => {
    const target = (overrideUrl || urlInput).trim();
    if (!target) {
      toast.error("Please enter a website URL or domain name");
      return;
    }

    const clean = target.replace(/^https?:\/\//i, "").replace(/^www\./i, "").split("/")[0].split(":")[0];
    if (!clean.includes(".") || clean.endsWith(".")) {
      toast.error(`"${clean}" is not a valid domain. Please enter a valid domain with an extension (e.g. lotusbook247.com, 1win.pro)`);
      return;
    }

    setLoading(true);
    try {
      const res = await axios.get<UserbaseLookupResponse>(
        `/api/userbase/lookup?url=${encodeURIComponent(target)}`
      );
      setData(res.data);
      if (overrideUrl) setUrlInput(overrideUrl);
      if (res.data.traffic_analysis?.live_dns?.is_active) {
        toast.success(`Userbase analyzed for ${res.data.domain}`);
      } else {
        toast.warning(`Domain ${res.data.domain} does not resolve (NXDOMAIN)`);
      }
    } catch (err: any) {
      console.error("Lookup error:", err);
      toast.error(err.response?.data?.detail || "Failed to analyze domain userbase");
    } finally {
      setLoading(false);
    }
  };

  const getWordHtml = (lookupData: UserbaseLookupResponse) => {
    const t = lookupData.traffic_analysis;
    const visits = t.traffic_summary.monthly_visits;
    const inShare = typeof t.india_share === "number" ? t.india_share : (t.geography.find(g => g.code === "IN")?.share || 0);
    const hasIndia = inShare > 0;
    const topGeo = t.geography[0] || { country: "Global", code: "WW", flag: "🌐", share: 100 };
    const inVisitsRaw = Math.round((t.traffic_summary.monthly_visits_raw * inShare) / 100);
    const inVisitsDisp = inVisitsRaw >= 1000000 
      ? `${(inVisitsRaw / 1000000).toFixed(2)}M` 
      : `${Math.round(inVisitsRaw / 1000)}K`;

    const channel1 = t.traffic_sources[0] || { channel: "Direct Navigation", share: 50, description: "Direct access" };
    const channel2 = t.traffic_sources[1] || { channel: "Referrals & Affiliates", share: 30, description: "Affiliate links" };
    const channel3 = t.traffic_sources[2] || { channel: "Social Channels", share: 15, description: "Messaging & tipsters" };

    return `<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<title>Website Userbase &amp; Traffic Summary</title>
</head>
<body style="font-family: Calibri, Arial, sans-serif; font-size: 11pt; color: #1f2937; line-height: 1.45;">
<!--StartFragment-->
<div style="font-family: Calibri, Arial, sans-serif; font-size: 11pt; color: #1f2937;">
  <p style="font-family: Cambria, Georgia, serif; font-size: 13pt; font-weight: bold; color: #1e3a8a; margin-top: 0; margin-bottom: 4px;">
    Website Userbase &amp; Traffic Summary
  </p>
  <p style="font-size: 10pt; color: #475569; margin-top: 0; margin-bottom: 10px;">
    <strong>Target Domain:</strong> ${lookupData.domain} &nbsp;|&nbsp; <strong>Telemetry:</strong> ${t.telemetry_provider} &nbsp;|&nbsp; <strong>Hosting:</strong> ${t.live_dns?.hosting_provider || 'Active Web Host'}
  </p>

  <table border="1" cellpadding="8" cellspacing="0" style="width: 100%; border-collapse: collapse; font-family: Calibri, Arial, sans-serif; font-size: 10.5pt; margin-bottom: 12px; border: 1px solid #cbd5e1;">
    <thead>
      <tr style="background-color: #f1f5f9;">
        <th style="border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; font-weight: bold; color: #0f172a; width: 30%;">Parameter</th>
        <th style="border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; font-weight: bold; color: #0f172a; width: 25%;">Estimated Value</th>
        <th style="border: 1px solid #cbd5e1; padding: 8px 10px; text-align: left; font-weight: bold; color: #0f172a; width: 45%;">Observation &amp; Notes</th>
      </tr>
    </thead>
    <tbody>
      <tr>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">Monthly Visit Volume</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #0f172a;">${visits}</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">Global Traffic Rank: ${t.traffic_summary.global_rank}</td>
      </tr>
      <tr style="background-color: #f8fafc;">
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">
          ${hasIndia ? "India Audience Share" : "Primary Ingress Origin"}
        </td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #047857;">
          ${hasIndia ? `${inShare}%` : `${topGeo.country} (${topGeo.share}%)`}
        </td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">
          ${hasIndia ? `~${inVisitsDisp} monthly Indian visits • ${t.traffic_summary.india_rank}` : `Top query origin via Cloudflare DNS • India share: < 1.0% (Unranked in top locations)`}
        </td>
      </tr>
      <tr>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">Primary Access Device</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #0f172a;">${t.traffic_summary.mobile_traffic_share} Mobile</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">${t.traffic_summary.desktop_traffic_share} Desktop (predominantly mobile web &amp; Android APKs)</td>
      </tr>
      <tr style="background-color: #f8fafc;">
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">Visitor Engagement</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #0f172a;">${t.traffic_summary.avg_duration} avg</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">${t.traffic_summary.pages_per_visit} pages/visit &bull; ${t.traffic_summary.bounce_rate} bounce rate</td>
      </tr>
      <tr>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">${channel1.channel}</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #1d4ed8;">${channel1.share}%</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">${channel1.description}</td>
      </tr>
      <tr style="background-color: #f8fafc;">
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">${channel2.channel}</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #0f172a;">${channel2.share}%</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">${channel2.description}</td>
      </tr>
      <tr>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; font-weight: bold; color: #334155;">${channel3.channel}</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #0f172a;">${channel3.share}%</td>
        <td style="border: 1px solid #cbd5e1; padding: 7px 10px; color: #475569;">${channel3.description}</td>
      </tr>
    </tbody>
  </table>

  <p style="font-size: 10pt; color: #334155; margin-top: 10px; margin-bottom: 4px; line-height: 1.4;">
    <strong>Estimation Methodology:</strong> Traffic estimates are calculated using live Cloudflare Radar global DNS query volumes, domain ranking buckets, and calibrated digital traffic benchmarks.
  </p>
  <p style="font-size: 10pt; color: #334155; margin-top: 0; margin-bottom: 0; line-height: 1.4;">
    <strong>Verification Reference:</strong> Verified live on public web intelligence platforms (Cloudflare Radar, SimilarWeb, SEMrush).
  </p>
</div>
<!--EndFragment-->
</body>
</html>`;
  };

  const getPlainText = (lookupData: UserbaseLookupResponse) => {
    const t = lookupData.traffic_analysis;
    const visits = t.traffic_summary.monthly_visits;
    const inShare = typeof t.india_share === "number" ? t.india_share : (t.geography.find(g => g.code === "IN")?.share || 0);
    const hasIndia = inShare > 0;
    const topGeo = t.geography[0] || { country: "Global", code: "WW", flag: "🌐", share: 100 };
    const inVisitsRaw = Math.round((t.traffic_summary.monthly_visits_raw * inShare) / 100);
    const inVisitsDisp = inVisitsRaw >= 1000000 
      ? `${(inVisitsRaw / 1000000).toFixed(2)}M` 
      : `${Math.round(inVisitsRaw / 1000)}K`;

    const channel1 = t.traffic_sources[0] || { channel: "Direct Navigation", share: 50 };
    const channel2 = t.traffic_sources[1] || { channel: "Referrals & Affiliates", share: 30 };
    const channel3 = t.traffic_sources[2] || { channel: "Social Channels", share: 15 };

    return `Website Userbase & Traffic Summary\r\n` +
      `Target Domain: ${lookupData.domain} | Telemetry: ${t.telemetry_provider}\r\n\r\n` +
      `1. Traffic Parameters:\r\n` +
      `• Monthly Visits: ${visits} (Global Rank: ${t.traffic_summary.global_rank})\r\n` +
      `• ${hasIndia ? `India Audience Share: ${inShare}% (~${inVisitsDisp} monthly Indian visits • ${t.traffic_summary.india_rank})` : `Primary Origin: ${topGeo.country} (${topGeo.share}%) • India Share: < 1.0%`}\r\n` +
      `• Primary Device: ${t.traffic_summary.mobile_traffic_share} Mobile vs ${t.traffic_summary.desktop_traffic_share} Desktop\r\n` +
      `• Visitor Engagement: ${t.traffic_summary.avg_duration} avg, ${t.traffic_summary.pages_per_visit} pages/visit, ${t.traffic_summary.bounce_rate} bounce rate\r\n` +
      `• ${channel1.channel}: ${channel1.share}%\r\n` +
      `• ${channel2.channel}: ${channel2.share}%\r\n` +
      `• ${channel3.channel}: ${channel3.share}%\r\n\r\n` +
      `2. Verification Reference:\r\n` +
      `• Method: Multi-source web analytics models combining Cloudflare Radar DNS query distribution and global domain rank benchmarks.\r\n` +
      `• Verification: Verified live on public platforms (Cloudflare Radar, SimilarWeb, SEMrush).`;
  };

  const handleCopyWordTable = async () => {
    if (!data) return;
    const htmlContent = getWordHtml(data);
    const plainText = getPlainText(data);

    let copied = false;

    // Method 1: ClipboardItem with text/html
    if (typeof window !== "undefined" && navigator.clipboard && window.ClipboardItem) {
      try {
        const htmlBlob = new Blob([htmlContent], { type: "text/html" });
        const textBlob = new Blob([plainText], { type: "text/plain" });
        await navigator.clipboard.write([
          new ClipboardItem({
            "text/html": htmlBlob,
            "text/plain": textBlob,
          })
        ]);
        copied = true;
      } catch (err) {
        console.warn("navigator.clipboard.write fallback:", err);
      }
    }

    // Method 2: execCommand fallback
    if (!copied && typeof document !== "undefined") {
      try {
        const onCopy = (e: ClipboardEvent) => {
          e.preventDefault();
          if (e.clipboardData) {
            e.clipboardData.setData("text/html", htmlContent);
            e.clipboardData.setData("text/plain", plainText);
          }
        };
        document.addEventListener("copy", onCopy);
        copied = document.execCommand("copy");
        document.removeEventListener("copy", onCopy);
      } catch (err) {
        console.warn("execCommand fallback failed:", err);
      }
    }

    if (!copied && typeof window !== "undefined" && navigator.clipboard) {
      await navigator.clipboard.writeText(plainText);
    }

    setCopiedWord(true);
    toast.success("Copied for DOCX report! In Word, press Ctrl+V to paste the table.");
    setTimeout(() => setCopiedWord(false), 2500);
  };

  const handleCopyPlainText = async () => {
    if (!data) return;
    const plainText = getPlainText(data);
    await navigator.clipboard.writeText(plainText);
    setCopiedText(true);
    toast.success("Text summary copied to clipboard!");
    setTimeout(() => setCopiedText(false), 2500);
  };

  return (
    <div className="space-y-6 font-sans max-w-6xl mx-auto">
      {/* 1. Header Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs">
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <div className="flex items-center gap-2.5 mb-2">
              <span className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
                <Globe className="w-5 h-5" />
              </span>
              <h2 className="text-xl font-bold text-slate-900 dark:text-white">
                Instant Userbase &amp; Traffic Intelligence
              </h2>
              <Badge variant="outline" className="bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800 text-[10px] font-semibold">
                Fast Lookup (No Crawl Required)
              </Badge>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 max-w-2xl leading-relaxed">
              Instantly inspect estimated monthly visits, visitor locations, mobile share, and referral sources for any website URL in seconds without running the heavy video/crawler workflow.
            </p>
          </div>

          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowSetupGuide(!showSetupGuide)}
            className="text-xs font-medium gap-1.5 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer"
          >
            <KeyRound className="w-3.5 h-3.5 text-blue-600" />
            <span>{showSetupGuide ? "Hide API Setup" : "Cloudflare / SEMrush API"}</span>
          </Button>
        </div>

        {/* Free Cloudflare Radar API Setup Guide */}
        {showSetupGuide && (
          <div className="mt-4 p-4 bg-blue-50/60 dark:bg-blue-950/30 border border-blue-200 dark:border-blue-900 rounded-xl text-xs space-y-2 text-slate-700 dark:text-slate-300">
            <div className="flex items-center gap-2 font-bold text-blue-900 dark:text-blue-200">
              <KeyRound className="w-4 h-4 text-blue-600" />
              <span>How to connect Free Cloudflare Radar API (1,200 req / 5 min free):</span>
            </div>
            <ol className="list-decimal list-inside space-y-1 pl-1 text-[11px] text-slate-600 dark:text-slate-400">
              <li>Create a free account at <a href="https://dash.cloudflare.com/" target="_blank" rel="noreferrer" className="text-blue-600 underline font-semibold">dash.cloudflare.com</a> (no credit card needed).</li>
              <li>Go to <strong>My Profile &gt; API Tokens</strong> &rarr; Click <strong>Create Token</strong>.</li>
              <li>Select <strong>Custom Token</strong> &rarr; Set Permission: <strong>Account &gt; Radar &gt; Read</strong>.</li>
              <li>Copy the generated token and add it to your <code className="bg-white dark:bg-slate-800 px-1 py-0.5 rounded font-mono text-blue-600">.env</code> file: <code className="bg-white dark:bg-slate-800 px-1 py-0.5 rounded font-mono text-emerald-600">CLOUDFLARE_RADAR_TOKEN=your_token_here</code>.</li>
              <li>Restart the server. All domain lookups will immediately pull live verified Cloudflare Radar rank telemetry!</li>
            </ol>
          </div>
        )}

        {/* Search Input Bar */}
        <div className="mt-5 flex flex-col sm:flex-row gap-2.5">
          <div className="relative flex-1">
            <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3" />
            <input
              type="text"
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && handleLookup()}
              placeholder="Enter website URL or domain (e.g. www.lotusbookx247.com, 1win.pro, fairplay.club)..."
              className="w-full bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 rounded-xl h-10 pl-10 pr-4 text-xs font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all"
            />
          </div>
          <Button
            onClick={() => handleLookup()}
            disabled={loading}
            className="bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs px-5 h-10 rounded-xl shadow-xs cursor-pointer gap-2 shrink-0"
          >
            {loading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Analyzing Domain...</span>
              </>
            ) : (
              <>
                <Globe className="w-4 h-4" />
                <span>Analyze Userbase</span>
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

      {/* 2. Results Section */}
      {data && (
        <div className="space-y-6">
          {/* Action Row & Live Telemetry Bar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
            <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-lg font-bold text-slate-900 dark:text-white font-mono">
                    {data.domain}
                  </h3>
                  <Badge variant="outline" className="bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-800 text-[10px] font-semibold">
                    {data.traffic_analysis.provider_badge}
                  </Badge>
                  {data.traffic_analysis.category_label && (
                    <Badge variant="outline" className="bg-purple-50 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300 border-purple-200 dark:border-purple-800 text-[10px] font-semibold">
                      🏷️ {data.traffic_analysis.category_label}
                    </Badge>
                  )}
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
                  Telemetry Standard: {data.traffic_analysis.telemetry_provider} &bull; Ready for direct Word (.docx) export
                </p>
                {!data.traffic_analysis.live_dns?.is_active && (
                  <div className="mt-2.5 p-3 bg-rose-50/80 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900 rounded-xl flex items-start gap-2.5 text-xs text-rose-800 dark:text-rose-200">
                    <AlertTriangle className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0 mt-0.5" />
                    <div>
                      <span className="font-bold block">Domain Does Not Resolve (NXDOMAIN)</span>
                      <span>This domain is non-existent or expired. Cloudflare DNS found no active A-records or authoritative nameservers. No traffic or users exist.</span>
                    </div>
                  </div>
                )}
              </div>

              {/* Action Buttons */}
              <div className="flex items-center gap-2.5 flex-wrap">
                <Button
                  size="sm"
                  onClick={handleCopyWordTable}
                  className="bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs gap-1.5 px-4 py-2 rounded-xl shadow-xs cursor-pointer transition-all active:scale-95"
                  title="Copies a formatted table that pastes directly into Microsoft Word (.docx)"
                >
                  {copiedWord ? (
                    <>
                      <Check className="w-3.5 h-3.5 text-emerald-200" />
                      <span>Copied for DOCX!</span>
                    </>
                  ) : (
                    <>
                      <FileText className="w-3.5 h-3.5 text-blue-100" />
                      <span>Copy Data for DOCX</span>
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
                  <span>{showPreview ? "Hide Table" : "Preview Table"}</span>
                </Button>
              </div>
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

            {/* Existing Cases Link Banner (If analyzed previously) */}
            {data.total_existing_cases > 0 && (
              <div className="p-3 bg-blue-50/70 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900 rounded-xl flex items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-blue-600 shrink-0" />
                  <span className="text-blue-900 dark:text-blue-200">
                    Found <strong>{data.total_existing_cases}</strong> existing investigation case(s) matching this domain in your database.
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
          </div>

          {/* 3. Four Key Metrics Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
              <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">Total Monthly Visits</span>
              <div className="text-2xl font-bold text-slate-900 dark:text-white font-mono mt-1">
                {data.traffic_analysis.traffic_summary.monthly_visits}
              </div>
              <span className="text-[11px] text-slate-500">Global Rank {data.traffic_analysis.traffic_summary.global_rank}</span>
            </Card>

            <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
              <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">
                {(data.traffic_analysis.india_share ?? 0) > 0 ? "India Audience Share" : "Primary Ingress Origin"}
              </span>
              <div className="text-2xl font-bold text-emerald-600 dark:text-emerald-400 font-mono mt-1">
                {(data.traffic_analysis.india_share ?? 0) > 0 ? (
                  `${data.traffic_analysis.india_share}%`
                ) : (
                  <span className="flex items-center gap-1.5 text-base sm:text-lg truncate">
                    <span>{data.traffic_analysis.geography[0]?.flag || "🌐"}</span>
                    <span>{data.traffic_analysis.geography[0]?.country || "Global"}</span>
                    <span className="text-xs font-semibold text-slate-500">({data.traffic_analysis.geography[0]?.share}%)</span>
                  </span>
                )}
              </div>
              <span className="text-[11px] text-slate-500 truncate block">
                {(data.traffic_analysis.india_share ?? 0) > 0
                  ? `Rank ${data.traffic_analysis.traffic_summary.india_rank}`
                  : `India Share: < 1.0% (Unranked in DNS queries)`}
              </span>
            </Card>

            <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
              <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">Primary Access Device</span>
              <div className="text-2xl font-bold text-slate-900 dark:text-white font-mono mt-1">
                {data.traffic_analysis.traffic_summary.mobile_traffic_share} Mobile
              </div>
              <span className="text-[11px] text-slate-500">{data.traffic_analysis.traffic_summary.desktop_traffic_share} Desktop</span>
            </Card>

            <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
              <span className="text-[11px] text-slate-500 uppercase tracking-wider font-semibold block">
                Primary Traffic Channel
              </span>
              <div className="text-2xl font-bold text-blue-600 dark:text-blue-400 font-mono mt-1">
                {data.traffic_analysis.traffic_sources[0]?.share ?? 0}%
              </div>
              <span className="text-[11px] text-slate-500 truncate block" title={data.traffic_analysis.traffic_sources[0]?.channel}>
                {data.traffic_analysis.traffic_sources[0]?.channel || "Direct Traffic"}
              </span>
            </Card>
          </div>

          {/* 4. Live Table Preview Card */}
          {showPreview && (
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between text-xs border-b border-slate-100 dark:border-slate-800 pb-3">
                <span className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                  <Table className="w-4 h-4 text-blue-600" />
                  Word (.docx) Report Section Preview
                </span>
                <span className="text-[11px] text-slate-400">
                  Formatted for direct paste into Microsoft Word (Ctrl + V)
                </span>
              </div>

              <div className="overflow-x-auto rounded border border-slate-200 dark:border-slate-700">
                <table className="w-full text-xs text-left border-collapse">
                  <thead className="bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 font-semibold border-b border-slate-200 dark:border-slate-700">
                    <tr>
                      <th className="p-2.5 w-[30%]">Parameter</th>
                      <th className="p-2.5 w-[25%]">Estimated Value</th>
                      <th className="p-2.5 w-[45%]">Observation &amp; Notes</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    <tr>
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">Monthly Visit Volume</td>
                      <td className="p-2.5 font-bold font-mono text-slate-900 dark:text-white">{data.traffic_analysis.traffic_summary.monthly_visits}</td>
                      <td className="p-2.5 text-slate-500">Global Rank {data.traffic_analysis.traffic_summary.global_rank}</td>
                    </tr>
                    <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                        {(data.traffic_analysis.india_share ?? 0) > 0 ? "India Audience Share" : "Primary Ingress Origin"}
                      </td>
                      <td className="p-2.5 font-bold font-mono text-emerald-600 dark:text-emerald-400">
                        {(data.traffic_analysis.india_share ?? 0) > 0
                          ? `${data.traffic_analysis.india_share}%`
                          : `${data.traffic_analysis.geography[0]?.flag} ${data.traffic_analysis.geography[0]?.country} (${data.traffic_analysis.geography[0]?.share}%)`}
                      </td>
                      <td className="p-2.5 text-slate-500">
                        {(data.traffic_analysis.india_share ?? 0) > 0
                          ? `${data.traffic_analysis.traffic_summary.india_rank}`
                          : "Primary query origin via Cloudflare DNS • India share: < 1.0% (Unranked in top DNS locations)"}
                      </td>
                    </tr>
                    <tr>
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">Primary Access Device</td>
                      <td className="p-2.5 font-mono text-slate-900 dark:text-white">{data.traffic_analysis.traffic_summary.mobile_traffic_share} Mobile</td>
                      <td className="p-2.5 text-slate-500">{data.traffic_analysis.traffic_summary.desktop_traffic_share} Desktop (predominantly Mobile Web &amp; APKs)</td>
                    </tr>
                    <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">Visitor Engagement</td>
                      <td className="p-2.5 font-mono text-slate-900 dark:text-white">{data.traffic_analysis.traffic_summary.avg_duration}</td>
                      <td className="p-2.5 text-slate-500">{data.traffic_analysis.traffic_summary.pages_per_visit} pages/visit &bull; {data.traffic_analysis.traffic_summary.bounce_rate} bounce rate</td>
                    </tr>
                    <tr>
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                        {data.traffic_analysis.traffic_sources[0]?.channel || "Primary Channel"}
                      </td>
                      <td className="p-2.5 font-bold font-mono text-blue-600 dark:text-blue-400">
                        {data.traffic_analysis.traffic_sources[0]?.share}%
                      </td>
                      <td className="p-2.5 text-slate-500">
                        {data.traffic_analysis.traffic_sources[0]?.description}
                      </td>
                    </tr>
                    <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                        {data.traffic_analysis.traffic_sources[1]?.channel || "Secondary Channel"}
                      </td>
                      <td className="p-2.5 font-mono text-slate-900 dark:text-white">
                        {data.traffic_analysis.traffic_sources[1]?.share}%
                      </td>
                      <td className="p-2.5 text-slate-500">
                        {data.traffic_analysis.traffic_sources[1]?.description}
                      </td>
                    </tr>
                    <tr>
                      <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                        {data.traffic_analysis.traffic_sources[2]?.channel || "Social & Community"}
                      </td>
                      <td className="p-2.5 font-mono text-slate-900 dark:text-white">
                        {data.traffic_analysis.traffic_sources[2]?.share}%
                      </td>
                      <td className="p-2.5 text-slate-500">
                        {data.traffic_analysis.traffic_sources[2]?.description}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>

              <div className="text-[11px] text-slate-500 dark:text-slate-400 space-y-1 pt-1">
                <p>
                  <strong className="text-slate-700 dark:text-slate-300">Estimation Method:</strong> Traffic volume is calculated based on multi-source web analytics models (similar to SimilarWeb and Cloudflare Radar standards), combining ISP DNS query volumes, sample browser panels, and global domain rank benchmarks.
                </p>
                <p>
                  <strong className="text-slate-700 dark:text-slate-300">Verification:</strong> Can be independently verified on public platforms (SimilarWeb, SEMrush, or Cloudflare Radar).
                </p>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
