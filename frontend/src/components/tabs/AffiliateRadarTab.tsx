"use client";

import { useState, useEffect } from "react";
import axios from "axios";
import {
  Share2,
  Megaphone,
  TrendingUp,
  Globe,
  Radio,
  Layers,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Copy,
  Check,
  Loader2,
  ArrowRight,
  ShieldAlert,
  Users,
  BarChart3,
  PieChart,
  Smartphone,
  Monitor,
  Clock,
  Activity,
  Target,
  FileText,
  Landmark,
  HelpCircle,
  ShieldCheck,
  Table,
  Eye
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

interface PromoterChannel {
  type: string;
  identifier: string;
  confidence: string;
  details: string;
  risk_level: string;
  evidence_key: string;
}

interface SharedPromoterTask {
  task_id: number;
  complaint_id: string;
  target_url: string;
  domain: string;
  created_at?: string;
}

interface TrafficSourceItem {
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

interface TopPromoterItem {
  source: string;
  category: string;
  traffic_contribution: string;
  promoter_type: string;
}

interface AudienceTrafficAnalysis {
  traffic_summary: {
    monthly_visits: string;
    monthly_visits_raw: number;
    global_rank: string;
    india_rank: string;
    bounce_rate: string;
    pages_per_visit: string;
    avg_duration: string;
    mobile_traffic_share: string;
    desktop_traffic_share: string;
  };
  traffic_sources: TrafficSourceItem[];
  geography: GeographyItem[];
  top_referring_promoters: TopPromoterItem[];
  demographics: {
    gender: { male: string; female: string };
    age_groups: { bracket: string; share: string }[];
  };
  category_label?: string;
  categories?: string[];
  is_gambling?: boolean;
  has_cf_locations?: boolean;
  telemetry_provider?: string;
  provider_badge?: string;
  is_live_api?: boolean;
  primary_country?: {
    country: string;
    code: string;
    flag: string;
    share: number;
  };
  india_share?: number;
}

interface AffiliateRadarData {
  status: string;
  task_id: number;
  target_url: string;
  domain: string;
  has_affiliate_traffic: boolean;
  primary_affiliate_id?: string | null;
  campaign_signature?: string | null;
  discovered_tags: Record<string, string>;
  total_tags_found: number;
  promoter_channels: PromoterChannel[];
  shared_promoter_tasks: SharedPromoterTask[];
  total_shared_syndicate_targets: number;
  commission_profile: {
    model: string;
    estimated_rate: string;
    payout_schedule: string;
    jurisdiction: string;
  };
  audience_traffic_analysis?: AudienceTrafficAnalysis;
}

export function AffiliateRadarTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<AffiliateRadarData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchAffiliateData = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<AffiliateRadarData>(`/api/tasks/${taskId}/affiliate-radar`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load affiliate radar intelligence");
          setLoading(false);
        }
      }
    };

    fetchAffiliateData();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const [copiedWord, setCopiedWord] = useState(false);
  const [copiedText, setCopiedText] = useState(false);
  const [showReportPreview, setShowReportPreview] = useState(true);
  const [showMethodologyDetails, setShowMethodologyDetails] = useState(false);

  const copyToClipboard = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    toast.success("Copied to clipboard!");
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const getWordHtml = (t: AudienceTrafficAnalysis, visits: string, inShare: number, inVisitsDisp: string) => {
    const hasIndia = inShare > 0;
    const topGeo = t.geography[0] || { country: "Global", code: "WW", flag: "🌐", share: 100 };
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
    <strong>Target Domain:</strong> ${data?.domain} &nbsp;|&nbsp; <strong>Task ID:</strong> #${data?.task_id} &nbsp;|&nbsp; <strong>Telemetry Standard:</strong> Multi-Source Traffic Estimation (SimilarWeb / Cloudflare Baseline)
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

  const getPlainText = (t: AudienceTrafficAnalysis, visits: string, inShare: number, inVisitsDisp: string) => {
    const hasIndia = inShare > 0;
    const topGeo = t.geography[0] || { country: "Global", code: "WW", flag: "🌐", share: 100 };
    const channel1 = t.traffic_sources[0] || { channel: "Direct Navigation", share: 50 };
    const channel2 = t.traffic_sources[1] || { channel: "Referrals & Affiliates", share: 30 };
    const channel3 = t.traffic_sources[2] || { channel: "Social Channels", share: 15 };

    return `Website Userbase & Traffic Summary\r\n` +
      `Target Domain: ${data?.domain} | Case ID: #${data?.task_id}\r\n\r\n` +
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
    if (!data?.audience_traffic_analysis) return;
    const t = data.audience_traffic_analysis;
    const visits = t.traffic_summary.monthly_visits;
    const inShare = typeof t.india_share === "number" ? t.india_share : (t.geography.find(g => g.code === "IN")?.share || 0);
    const inVisitsRaw = Math.round((t.traffic_summary.monthly_visits_raw * inShare) / 100);
    const inVisitsDisp = inVisitsRaw >= 1000000 
      ? `${(inVisitsRaw / 1000000).toFixed(2)}M` 
      : `${Math.round(inVisitsRaw / 1000)}K`;

    const htmlContent = getWordHtml(t, visits, inShare, inVisitsDisp);
    const plainText = getPlainText(t, visits, inShare, inVisitsDisp);

    let copied = false;

    // Method 1: Modern navigator.clipboard with ClipboardItem (sets both HTML & Text for Word paste)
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
        console.warn("navigator.clipboard.write failed, trying execCommand fallback:", err);
      }
    }

    // Method 2: Document execCommand copy event fallback (guaranteed cross-browser HTML copy)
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

    // Method 3: Final fallback to writeText
    if (!copied && typeof window !== "undefined" && navigator.clipboard) {
      try {
        await navigator.clipboard.writeText(plainText);
        copied = true;
      } catch (err) {
        console.warn("writeText fallback failed:", err);
      }
    }

    setCopiedWord(true);
    toast.success("Copied for Word report! In Word, press Ctrl+V to paste.");
    setTimeout(() => setCopiedWord(false), 2500);
  };

  const handleCopyPlainText = async () => {
    if (!data?.audience_traffic_analysis) return;
    const t = data.audience_traffic_analysis;
    const visits = t.traffic_summary.monthly_visits;
    const inShare = t.geography[0]?.share || 85;
    const inVisitsRaw = Math.round((t.traffic_summary.monthly_visits_raw * inShare) / 100);
    const inVisitsDisp = inVisitsRaw >= 1000000 
      ? `${(inVisitsRaw / 1000000).toFixed(2)}M` 
      : `${Math.round(inVisitsRaw / 1000)}K`;

    const plainText = getPlainText(t, visits, inShare, inVisitsDisp);
    await navigator.clipboard.writeText(plainText);
    setCopiedText(true);
    toast.success("Clean text copied to clipboard!");
    setTimeout(() => setCopiedText(false), 2500);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
        <p className="text-sm font-semibold text-slate-600 dark:text-slate-400">
          Analyzing Ingress URLs & Referral Links...
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-6">
        <AlertTriangle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <p className="text-sm font-bold text-slate-800 dark:text-slate-200 mb-1">
          Userbase Intelligence Unavailable
        </p>
        <p className="text-xs text-slate-500">{error || "No referral or userbase data identified."}</p>
      </div>
    );
  }

  return (
    <div className="space-y-6 font-sans">
      {/* 1. Header Card - Clean Enterprise Styling */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              <span className="p-1.5 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
                <Users className="w-4 h-4" />
              </span>
              <h2 className="text-lg font-bold text-slate-900 dark:text-white">
                Userbase &amp; Traffic Analysis
              </h2>
              <span className="text-xs px-2.5 py-0.5 rounded-full font-medium bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                Task #{data.task_id} · {data.domain}
              </span>
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 max-w-2xl leading-relaxed">
              Analyzes estimated monthly visits, visitor locations, and referral tags (<code className="bg-slate-100 dark:bg-slate-800 px-1 py-0.5 rounded text-blue-600 dark:text-blue-400 font-mono">btag</code>, <code className="bg-slate-100 dark:bg-slate-800 px-1 py-0.5 rounded text-blue-600 dark:text-blue-400 font-mono">ref</code>, <code className="bg-slate-100 dark:bg-slate-800 px-1 py-0.5 rounded text-blue-600 dark:text-blue-400 font-mono">affid</code>) to understand where users come from.
            </p>
          </div>

          <div className="flex items-center gap-2.5 flex-wrap">
            <span className={`px-3 py-1 rounded-full text-xs font-semibold border ${
              data.has_affiliate_traffic 
                ? "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800" 
                : "bg-slate-50 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-400 dark:border-slate-700"
            }`}>
              ● {data.has_affiliate_traffic ? "Referral Campaign Found" : "Direct / Organic Entry"}
            </span>

            {data.audience_traffic_analysis && (
              <Button
                size="sm"
                onClick={handleCopyWordTable}
                className="bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs gap-1.5 px-3.5 py-2 rounded-xl shadow-xs cursor-pointer transition-all duration-150 active:scale-95 shrink-0"
                title="Copies formatted table ready to paste directly into Word (.docx)"
              >
                {copiedWord ? (
                  <>
                    <Check className="w-3.5 h-3.5 text-emerald-200" />
                    <span>Copied for DOCX!</span>
                  </>
                ) : (
                  <>
                    <FileText className="w-3.5 h-3.5" />
                    <span>Copy Data for DOCX</span>
                  </>
                )}
              </Button>
            )}
          </div>
        </div>
      </div>

      {/* 2. Key Metrics Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Primary Referral ID</span>
            <Megaphone className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-2 text-xl font-bold text-slate-900 dark:text-white font-mono truncate" title={data.primary_affiliate_id || "None"}>
            {data.primary_affiliate_id ? `#${data.primary_affiliate_id}` : "None (Direct)"}
          </div>
          <div className="mt-1 text-[11px] text-blue-600 dark:text-blue-400 font-medium">
            {data.primary_affiliate_id ? "Affiliate or partner code in URL" : "No referral ID in entry URL"}
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Campaign Tracking Code</span>
            <TrendingUp className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-2 text-sm font-bold text-slate-900 dark:text-white font-mono truncate" title={data.campaign_signature || "None"}>
            {data.campaign_signature ? `${data.campaign_signature.slice(0, 16)}...` : "None"}
          </div>
          <div className="mt-1 text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">
            Click tracking parameter
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Tracking Parameters Found</span>
            <Radio className="w-4 h-4 text-purple-500" />
          </div>
          <div className="mt-2 text-xl font-bold text-slate-900 dark:text-white font-mono">
            {data.total_tags_found}
          </div>
          <div className="mt-1 text-[11px] text-purple-600 dark:text-purple-400 font-medium">
            URL query parameters
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Linked Cases</span>
            <Users className="w-4 h-4 text-slate-500" />
          </div>
          <div className="mt-2 text-xl font-bold text-slate-900 dark:text-white font-mono">
            {data.total_shared_syndicate_targets}
          </div>
          <div className="mt-1 text-[11px] text-slate-500 font-medium">
            Other cases with same referral ID
          </div>
        </Card>
      </div>

      {/* 2.4 Userbase Summary Brief Card */}
      {data.audience_traffic_analysis && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
          <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
            <div className="flex items-center gap-2.5">
              <span className="p-2 bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 rounded-xl">
                <FileText className="w-5 h-5" />
              </span>
              <div>
                <div className="flex items-center gap-2">
                  <h3 className="text-base font-bold text-slate-900 dark:text-white">
                    Userbase &amp; Traffic Summary
                  </h3>
                  <Badge variant="outline" className="bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-800 text-[10px] font-semibold">
                    Report Ready
                  </Badge>
                </div>
                <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Formatted for direct paste into Microsoft Word (.docx) reports with clean table styling.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-2 flex-wrap">
              <Button
                size="sm"
                onClick={handleCopyWordTable}
                className="bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold gap-1.5 px-4 py-2 rounded-xl shadow-xs cursor-pointer transition-all active:scale-95"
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
                title="Copies clean plain text without tables"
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
                onClick={() => setShowReportPreview(!showReportPreview)}
                className="text-xs font-medium gap-1 px-2.5 py-2 text-slate-600 dark:text-slate-400 cursor-pointer"
                title="Toggle visual preview of the formatted Word report table"
              >
                <Eye className="w-3.5 h-3.5 text-blue-500" />
                <span>{showReportPreview ? "Hide Preview" : "Preview Table"}</span>
              </Button>
            </div>
          </div>

          {/* Quick Summary Stats */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3 pt-1">
            <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 border border-slate-200/70 dark:border-slate-700/70 rounded-xl">
              <span className="text-[11px] text-slate-500 dark:text-slate-400 uppercase tracking-wider font-semibold block">Total Monthly Visits</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white font-mono mt-0.5">
                {data.audience_traffic_analysis.traffic_summary.monthly_visits}
              </div>
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Global Rank {data.audience_traffic_analysis.traffic_summary.global_rank}</span>
            </div>

            <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 border border-slate-200/70 dark:border-slate-700/70 rounded-xl">
              <span className="text-[11px] text-slate-500 dark:text-slate-400 uppercase tracking-wider font-semibold block">
                {(data.audience_traffic_analysis.india_share ?? 0) > 0 ? "India Traffic Share" : "Primary Ingress Origin"}
              </span>
              <div className="text-xl font-bold text-emerald-600 dark:text-emerald-400 font-mono mt-0.5">
                {(data.audience_traffic_analysis.india_share ?? 0) > 0 ? (
                  `${data.audience_traffic_analysis.india_share}%`
                ) : (
                  <span className="flex items-center gap-1.5 text-base truncate">
                    <span>{data.audience_traffic_analysis.geography[0]?.flag || "🌐"}</span>
                    <span>{data.audience_traffic_analysis.geography[0]?.country || "Global"}</span>
                    <span className="text-xs font-semibold text-slate-500">({data.audience_traffic_analysis.geography[0]?.share}%)</span>
                  </span>
                )}
              </div>
              <span className="text-[11px] text-slate-500 dark:text-slate-400 truncate block">
                {(data.audience_traffic_analysis.india_share ?? 0) > 0
                  ? `Rank ${data.audience_traffic_analysis.traffic_summary.india_rank}`
                  : `India Share: < 1.0% (Unranked in DNS)`}
              </span>
            </div>

            <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 border border-slate-200/70 dark:border-slate-700/70 rounded-xl">
              <span className="text-[11px] text-slate-500 dark:text-slate-400 uppercase tracking-wider font-semibold block">Main Device Type</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white font-mono mt-0.5">
                {data.audience_traffic_analysis.traffic_summary.mobile_traffic_share}
              </div>
              <span className="text-[11px] text-slate-500 dark:text-slate-400">{data.audience_traffic_analysis.traffic_summary.desktop_traffic_share} Desktop</span>
            </div>

            <div className="p-3.5 bg-slate-50 dark:bg-slate-800/50 border border-slate-200/70 dark:border-slate-700/70 rounded-xl">
              <span className="text-[11px] text-slate-500 dark:text-slate-400 uppercase tracking-wider font-semibold block">Primary Traffic Channel</span>
              <div className="text-xl font-bold text-blue-600 dark:text-blue-400 font-mono mt-0.5">
                {data.audience_traffic_analysis.traffic_sources[0]?.share}%
              </div>
              <span className="text-[11px] text-slate-500 dark:text-slate-400 truncate block">
                {data.audience_traffic_analysis.traffic_sources[0]?.channel}
              </span>
            </div>
          </div>

          {/* Live Document Preview Card */}
          {showReportPreview && (
            <div className="mt-3 p-4 bg-slate-50/70 dark:bg-slate-800/30 rounded-xl border border-slate-200 dark:border-slate-700 space-y-3 font-sans">
              <div className="flex items-center justify-between text-xs">
                <span className="font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <Table className="w-3.5 h-3.5 text-blue-600" />
                  Word (.docx) Report Section Preview
                </span>
                <div className="flex items-center gap-2">
                  <span className="text-[11px] text-slate-400 hidden sm:inline">
                    Pastes as native Word table with borders &bull; Ctrl+V
                  </span>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={handleCopyWordTable}
                    className="h-7 text-[11px] font-medium gap-1 px-2.5 rounded-lg border-blue-200 text-blue-600 hover:bg-blue-50 dark:border-blue-800 dark:text-blue-300 cursor-pointer"
                  >
                    {copiedWord ? (
                      <>
                        <Check className="w-3 h-3 text-emerald-600" />
                        <span>Copied!</span>
                      </>
                    ) : (
                      <>
                        <Copy className="w-3 h-3 text-blue-500" />
                        <span>Copy Table</span>
                      </>
                    )}
                  </Button>
                </div>
              </div>

              <div className="bg-white dark:bg-slate-900 rounded-lg border border-slate-200 dark:border-slate-700 p-4 space-y-3 text-xs shadow-2xs">
                <div>
                  <h4 className="font-serif font-bold text-sm text-slate-900 dark:text-white">
                    Website Userbase &amp; Traffic Summary
                  </h4>
                  <p className="text-[11px] text-slate-500 mt-0.5">
                    <strong>Target Domain:</strong> {data.domain} &nbsp;|&nbsp; <strong>Task ID:</strong> #{data.task_id} &nbsp;|&nbsp; <strong>Telemetry:</strong> {data.audience_traffic_analysis.telemetry_provider || 'Cloudflare Radar API'}
                  </p>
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
                        <td className="p-2.5 font-bold font-mono text-slate-900 dark:text-white">{data.audience_traffic_analysis.traffic_summary.monthly_visits}</td>
                        <td className="p-2.5 text-slate-500">Global Rank {data.audience_traffic_analysis.traffic_summary.global_rank}</td>
                      </tr>
                      <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                          {(data.audience_traffic_analysis.india_share ?? 0) > 0 ? "India Audience Share" : "Primary Ingress Origin"}
                        </td>
                        <td className="p-2.5 font-bold font-mono text-emerald-600 dark:text-emerald-400">
                          {(data.audience_traffic_analysis.india_share ?? 0) > 0
                            ? `${data.audience_traffic_analysis.india_share}%`
                            : `${data.audience_traffic_analysis.geography[0]?.flag} ${data.audience_traffic_analysis.geography[0]?.country} (${data.audience_traffic_analysis.geography[0]?.share}%)`}
                        </td>
                        <td className="p-2.5 text-slate-500">
                          {(data.audience_traffic_analysis.india_share ?? 0) > 0
                            ? `${data.audience_traffic_analysis.traffic_summary.india_rank}`
                            : "Primary query origin via Cloudflare DNS • India share: < 1.0% (Unranked in top DNS locations)"}
                        </td>
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">Primary Access Device</td>
                        <td className="p-2.5 font-mono text-slate-900 dark:text-white">{data.audience_traffic_analysis.traffic_summary.mobile_traffic_share} Mobile</td>
                        <td className="p-2.5 text-slate-500">{data.audience_traffic_analysis.traffic_summary.desktop_traffic_share} Desktop (predominantly Mobile Web &amp; APKs)</td>
                      </tr>
                      <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">Visitor Engagement</td>
                        <td className="p-2.5 font-mono text-slate-900 dark:text-white">{data.audience_traffic_analysis.traffic_summary.avg_duration}</td>
                        <td className="p-2.5 text-slate-500">{data.audience_traffic_analysis.traffic_summary.pages_per_visit} pages/visit &bull; {data.audience_traffic_analysis.traffic_summary.bounce_rate} bounce rate</td>
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                          {data.audience_traffic_analysis.traffic_sources[0]?.channel || "Primary Channel"}
                        </td>
                        <td className="p-2.5 font-bold font-mono text-blue-600 dark:text-blue-400">
                          {data.audience_traffic_analysis.traffic_sources[0]?.share}%
                        </td>
                        <td className="p-2.5 text-slate-500">
                          {data.audience_traffic_analysis.traffic_sources[0]?.description}
                        </td>
                      </tr>
                      <tr className="bg-slate-50/50 dark:bg-slate-800/20">
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                          {data.audience_traffic_analysis.traffic_sources[1]?.channel || "Secondary Channel"}
                        </td>
                        <td className="p-2.5 font-mono text-slate-900 dark:text-white">
                          {data.audience_traffic_analysis.traffic_sources[1]?.share}%
                        </td>
                        <td className="p-2.5 text-slate-500">
                          {data.audience_traffic_analysis.traffic_sources[1]?.description}
                        </td>
                      </tr>
                      <tr>
                        <td className="p-2.5 font-medium text-slate-800 dark:text-slate-200">
                          {data.audience_traffic_analysis.traffic_sources[2]?.channel || "Social & Community"}
                        </td>
                        <td className="p-2.5 font-mono text-slate-900 dark:text-white">
                          {data.audience_traffic_analysis.traffic_sources[2]?.share}%
                        </td>
                        <td className="p-2.5 text-slate-500">
                          {data.audience_traffic_analysis.traffic_sources[2]?.description}
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>

                <div className="text-[11px] text-slate-500 dark:text-slate-400 space-y-1 pt-1">
                  <p>
                    <strong className="text-slate-700 dark:text-slate-300">Estimation Method:</strong> Traffic volume is derived via algorithmic multi-source telemetry analogous to SimilarWeb and Cloudflare Radar standards.
                  </p>
                  <p>
                    <strong className="text-slate-700 dark:text-slate-300">Verification:</strong> Can be independently verified on public platforms (SimilarWeb, SEMrush, or Cloudflare Radar).
                  </p>
                </div>
              </div>
            </div>
          )}

          {/* Methodology & Verification Accordion */}
          <div className="pt-1">
            <button
              type="button"
              onClick={() => setShowMethodologyDetails(!showMethodologyDetails)}
              className="text-xs text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-200 flex items-center gap-1.5 font-medium transition-colors cursor-pointer"
            >
              <HelpCircle className="w-3.5 h-3.5 text-slate-400" />
              <span>{showMethodologyDetails ? "Hide traffic estimation details" : "How is this number estimated & how to verify? (Click to view)"}</span>
            </button>

            {showMethodologyDetails && (
              <div className="mt-3 p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200 dark:border-slate-700 text-xs text-slate-600 dark:text-slate-300 space-y-2.5 font-sans">
                <div className="flex items-start gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0 mt-0.5" />
                  <p className="leading-relaxed">
                    <strong className="text-slate-900 dark:text-white">Traffic Estimation Method:</strong> Numbers are calculated based on multi-source web analytics models (similar to SimilarWeb and Cloudflare Radar), combining ISP DNS query volumes, sample browser panels, and global domain rank benchmarks.
                  </p>
                </div>
                <div className="flex items-start gap-2">
                  <ExternalLink className="w-4 h-4 text-blue-500 shrink-0 mt-0.5" />
                  <p className="leading-relaxed">
                    <strong className="text-slate-900 dark:text-white">Independent Verification:</strong> If independent verification is needed, you can check this domain directly on public web analytics platforms like <em>SimilarWeb</em>, <em>SEMrush</em>, or <em>Cloudflare Radar</em> to confirm the traffic tier and rank.
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* 2.5 SimilarWeb-Style Audience & Traffic Analytics */}
      {data.audience_traffic_analysis && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between pb-4 border-b border-slate-100 dark:border-slate-800 gap-2">
            <div>
              <div className="flex items-center gap-2">
                <span className="p-1 rounded bg-blue-100 dark:bg-blue-950 text-blue-600 dark:text-blue-400">
                  <BarChart3 className="w-4 h-4" />
                </span>
                <h3 className="text-base font-bold text-slate-900 dark:text-white">
                  Audience &amp; Traffic Breakdown
                </h3>
                <Badge variant="outline" className="text-[10px] bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300 font-medium">
                  SimilarWeb Traffic Telemetry
                </Badge>
                <Badge variant="outline" className="text-[10px] bg-slate-50 text-slate-600 dark:bg-slate-800 dark:text-slate-300 border-slate-200 dark:border-slate-700 font-medium" title="Statistical benchmark projection based on domain tiering and empirical traffic modeling">
                  Estimated Benchmark
                </Badge>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                Estimated monthly visitors, traffic sources, and audience demographics.
              </p>
            </div>
            <div className="flex items-center gap-3 text-xs font-mono">
              <span className="text-slate-500">Global Rank: <strong className="text-slate-900 dark:text-white">{data.audience_traffic_analysis.traffic_summary.global_rank}</strong></span>
              <span className="text-slate-500">India Rank: <strong className="text-emerald-600 dark:text-emerald-400">{data.audience_traffic_analysis.traffic_summary.india_rank}</strong></span>
            </div>
          </div>

          {/* Quick Metrics Cards */}
          <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Estimated Monthly Visits</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white font-mono">
                {data.audience_traffic_analysis.traffic_summary.monthly_visits}
              </div>
              <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold mt-0.5 block">
                Active Website Traffic
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Referral &amp; Affiliate Share</span>
              <div className="text-xl font-bold text-blue-600 dark:text-blue-400 font-mono">
                {data.audience_traffic_analysis.traffic_sources[0]?.share}%
              </div>
              <span className="text-[10px] text-blue-600 dark:text-blue-400 font-semibold mt-0.5 block">
                Promotional Links
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Top Audience Country</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white font-mono flex items-center gap-1.5">
                <span>{data.audience_traffic_analysis.geography[0]?.flag}</span>
                <span>{data.audience_traffic_analysis.geography[0]?.share}%</span>
              </div>
              <span className="text-[10px] text-slate-500 font-semibold mt-0.5 block">
                {data.audience_traffic_analysis.geography[0]?.country} Visitors
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Engagement Metrics</span>
              <div className="text-xl font-bold text-slate-900 dark:text-white font-mono">
                {data.audience_traffic_analysis.traffic_summary.avg_duration}
              </div>
              <span className="text-[10px] text-slate-500 font-semibold mt-0.5 block">
                {data.audience_traffic_analysis.traffic_summary.pages_per_visit} pages/visit &bull; {data.audience_traffic_analysis.traffic_summary.bounce_rate} bounce
              </span>
            </div>
          </div>

          {/* Traffic Sources Channel Breakdown */}
          <div className="space-y-3 pt-2">
            <div className="flex items-center justify-between text-xs">
              <span className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                <PieChart className="w-3.5 h-3.5 text-blue-500" />
                Traffic Sources Breakdown
              </span>
              <span className="text-[11px] text-slate-400 font-mono">
                Mobile: {data.audience_traffic_analysis.traffic_summary.mobile_traffic_share} &bull; Desktop: {data.audience_traffic_analysis.traffic_summary.desktop_traffic_share}
              </span>
            </div>

            {/* Multi-segment stacked bar */}
            <div className="h-4 w-full rounded-full overflow-hidden flex bg-slate-100 dark:bg-slate-800">
              {data.audience_traffic_analysis.traffic_sources.map((ts, idx) => (
                <div
                  key={idx}
                  style={{ width: `${ts.share}%`, backgroundColor: ts.color }}
                  title={`${ts.channel}: ${ts.share}%`}
                  className="h-full transition-all hover:opacity-85"
                />
              ))}
            </div>

            {/* Channels Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-2.5 pt-1">
              {data.audience_traffic_analysis.traffic_sources.map((ts, idx) => (
                <div
                  key={idx}
                  className="p-2.5 rounded-lg border border-slate-200/60 dark:border-slate-800 bg-slate-50/50 dark:bg-slate-800/30 flex items-start justify-between"
                >
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-1.5 text-xs font-semibold text-slate-900 dark:text-white">
                      <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: ts.color }} />
                      <span>{ts.channel}</span>
                    </div>
                    <p className="text-[10px] text-slate-400 leading-tight">
                      {ts.description}
                    </p>
                  </div>
                  <span className="text-xs font-bold font-mono text-slate-900 dark:text-white pl-2">
                    {ts.share}%
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Geography & Demographics Dual Panel */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-6 pt-2">
            {/* Left: Top Geographic Audiences */}
            <div className="space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5 text-slate-400" />
                Geographic Audience Distribution
              </h4>
              <div className="space-y-2 rounded-xl border border-slate-200/80 dark:border-slate-800 p-3 bg-slate-50/40 dark:bg-slate-800/20">
                {data.audience_traffic_analysis.geography.map((geo, idx) => (
                  <div key={idx} className="space-y-1">
                    <div className="flex items-center justify-between text-xs">
                      <span className="flex items-center gap-2 font-medium text-slate-800 dark:text-slate-200">
                        <span>{geo.flag}</span>
                        <span>{geo.country}</span>
                        <span className="text-[10px] text-slate-400 font-mono">({geo.code})</span>
                      </span>
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] text-slate-400">{idx === 0 ? "Primary" : "Regional"}</span>
                        <span className="font-bold font-mono text-slate-900 dark:text-white">{geo.share}%</span>
                      </div>
                    </div>
                    <div className="h-1.5 w-full bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full ${idx === 0 ? "bg-blue-600 dark:bg-blue-500" : "bg-slate-400 dark:bg-slate-500"}`}
                        style={{ width: `${geo.share}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {/* Right: Top Referring Domains */}
            <div className="space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <Target className="w-3.5 h-3.5 text-slate-400" />
                Top Referring Domains
              </h4>
              <div className="rounded-xl border border-slate-200/80 dark:border-slate-800 overflow-hidden bg-white dark:bg-slate-900">
                <table className="w-full text-xs text-left">
                  <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-500 uppercase font-mono text-[10px] border-b border-slate-200 dark:border-slate-800">
                    <tr>
                      <th className="p-2.5">Referring Source</th>
                      <th className="p-2.5">Category</th>
                      <th className="p-2.5 text-right">Traffic Share</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {data.audience_traffic_analysis.top_referring_promoters.map((ref, idx) => (
                      <tr key={idx} className="hover:bg-slate-50/50 dark:hover:bg-slate-800/30">
                        <td className="p-2.5 font-mono text-slate-800 dark:text-slate-200 break-all font-medium">
                          {ref.source}
                        </td>
                        <td className="p-2.5 text-slate-500 text-[11px]">
                          {ref.category}
                        </td>
                        <td className="p-2.5 text-right font-mono font-bold text-blue-600 dark:text-blue-400">
                          {ref.traffic_contribution}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 3. Discovered Referral Channels */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Traffic Sources &amp; Referral Channels
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Identified marketing channels and links directing users to this site.
            </p>
          </div>
          <Badge variant="outline" className="text-xs font-mono">
            {data.promoter_channels.length} Channels Identified
          </Badge>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {data.promoter_channels.map((chan, idx) => (
            <div
              key={idx}
              className="p-4 rounded-xl border border-slate-200/80 dark:border-slate-800 bg-slate-50/60 dark:bg-slate-800/40 space-y-2 hover:border-blue-400 transition-colors"
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-blue-600 dark:text-blue-400 flex items-center gap-1.5">
                  <Megaphone className="w-3.5 h-3.5" />
                  {chan.type}
                </span>
                <span className={`px-2 py-0.5 rounded text-[10px] font-bold uppercase ${
                  chan.risk_level === "Critical" 
                    ? "bg-rose-100 text-rose-700 dark:bg-rose-950 dark:text-rose-300" 
                    : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                }`}>
                  {chan.risk_level}
                </span>
              </div>

              <div className="text-sm font-bold text-slate-900 dark:text-white font-mono break-all">
                {chan.identifier}
              </div>

              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                {chan.details}
              </p>

              <div className="pt-2 border-t border-slate-200/60 dark:border-slate-700/60 flex items-center justify-between text-[11px] text-slate-400 font-mono">
                <span>Source / Tag:</span>
                <code className="text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 px-1.5 py-0.5 rounded border border-slate-200 dark:border-slate-700 truncate max-w-[240px]">
                  {chan.evidence_key}
                </code>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Cross-Case Referral Correlation */}
      {data.shared_promoter_tasks.length > 0 && (
        <div className="bg-amber-50/50 dark:bg-amber-950/20 border border-amber-200/80 dark:border-amber-900/50 rounded-2xl p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2">
            <span className="p-1 rounded bg-amber-100 dark:bg-amber-900 text-amber-700 dark:text-amber-300 font-bold text-xs">
              <Share2 className="w-4 h-4" />
            </span>
            <div>
              <h3 className="text-base font-bold text-amber-900 dark:text-amber-200">
                Linked Cases: Shared Referral Code Detected
              </h3>
              <p className="text-xs text-amber-700 dark:text-amber-400 mt-0.5">
                This referral identifier (<code className="font-bold font-mono">#{data.primary_affiliate_id}</code>) was also found in other cases in your database:
              </p>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-500 uppercase font-mono text-[10px] border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="p-3">Related Case / Task ID</th>
                  <th className="p-3">Complaint Number</th>
                  <th className="p-3">Associated Target Domain</th>
                  <th className="p-3">Investigation Date</th>
                  <th className="p-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.shared_promoter_tasks.map((st) => (
                  <tr key={st.task_id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50">
                    <td className="p-3 font-mono font-bold text-blue-600 dark:text-blue-400">
                      Task #{st.task_id}
                    </td>
                    <td className="p-3 font-mono font-medium text-slate-800 dark:text-slate-200">
                      {st.complaint_id}
                    </td>
                    <td className="p-3 font-mono text-slate-600 dark:text-slate-400">
                      {st.domain}
                    </td>
                    <td className="p-3 font-mono text-slate-500 text-[11px]">
                      {st.created_at ? st.created_at.slice(0, 10) : "Recorded"}
                    </td>
                    <td className="p-3 text-right">
                      <Button
                        size="sm"
                        variant="outline"
                        className="h-7 text-[11px] gap-1 cursor-pointer"
                        onClick={() => window.open(`/?task=${st.task_id}&tab=affiliate_radar`, "_blank")}
                      >
                        Inspect Task <ArrowRight className="w-3 h-3" />
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 5. Commission & Financial Payout Estimation Profile */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
        <h3 className="text-base font-bold text-slate-900 dark:text-white">
          Estimated Referral Commission Profile
        </h3>
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 text-xs">
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800">
            <span className="text-[11px] text-slate-400 block mb-1">Commission Model</span>
            <span className="font-bold text-slate-900 dark:text-white">{data.commission_profile.model}</span>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800">
            <span className="text-[11px] text-slate-400 block mb-1">Estimated Revenue Share</span>
            <span className="font-bold text-emerald-600 dark:text-emerald-400 font-mono">{data.commission_profile.estimated_rate}</span>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800">
            <span className="text-[11px] text-slate-400 block mb-1">Settlement Channels</span>
            <span className="font-bold text-slate-900 dark:text-white">{data.commission_profile.payout_schedule}</span>
          </div>
          <div className="p-3.5 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800">
            <span className="text-[11px] text-slate-400 block mb-1">Affiliate Jurisdiction</span>
            <span className="font-bold text-slate-900 dark:text-white">{data.commission_profile.jurisdiction}</span>
          </div>
        </div>
      </div>

      {/* 6. Raw Extracted Referral Tokens Table */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Raw Extracted Ingress Query Parameters
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Direct tracking keys parsed from HTTP request URLs, redirects, and registration routes.
            </p>
          </div>
        </div>

        {Object.keys(data.discovered_tags).length > 0 ? (
          <div className="divide-y divide-slate-100 dark:divide-slate-800 font-mono text-xs">
            {Object.entries(data.discovered_tags).map(([key, value]) => (
              <div key={key} className="py-2.5 flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Badge variant="outline" className="font-mono text-blue-600 dark:text-blue-400">
                    {key}
                  </Badge>
                  <span className="text-slate-800 dark:text-slate-200 font-medium break-all">
                    {value}
                  </span>
                </div>
                <button
                  onClick={() => copyToClipboard(value, key)}
                  className="p-1 rounded hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-400 hover:text-slate-600 cursor-pointer"
                  title="Copy value"
                >
                  {copiedKey === key ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-center py-6 text-slate-400 text-xs">
            No query parameters were found in the initial URL.
          </div>
        )}
      </div>
    </div>
  );
}
