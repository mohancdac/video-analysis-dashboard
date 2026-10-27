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
  Target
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

  const copyToClipboard = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    toast.success("Copied to clipboard!");
    setTimeout(() => setCopiedKey(null), 2000);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
        <p className="text-sm font-semibold text-slate-600 dark:text-slate-400">
          Analyzing Ingress URLs & Reverse-Tracking Affiliate Promoters...
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-6">
        <AlertTriangle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <p className="text-sm font-bold text-slate-800 dark:text-slate-200 mb-1">
          Affiliate Radar Intelligence Unavailable
        </p>
        <p className="text-xs text-slate-500">{error || "No affiliate or referral data identified."}</p>
      </div>
    );
  }

  return (
    <div className="space-y-6 font-sans">
      {/* 1. Header Banner */}
      <div className="bg-gradient-to-r from-blue-950 via-slate-900 to-indigo-950 border border-blue-800/40 p-6 rounded-2xl text-white shadow-lg relative overflow-hidden">
        <div className="absolute right-0 top-0 w-96 h-96 bg-blue-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 relative z-10">
          <div>
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-blue-500/20 text-blue-300 border border-blue-400/30 mb-2">
              <Share2 className="w-3 h-3 text-blue-400" />
              <span>Acquisition &amp; Affiliate Promoter Radar</span>
            </div>
            <h2 className="text-2xl font-black text-white tracking-tight flex items-center gap-2">
              <span>🎯</span> Promoter Attribution &amp; Traffic Ingress
            </h2>
            <p className="text-xs text-slate-300 mt-1 max-w-2xl leading-relaxed">
              Traces referral tokens (<code className="bg-slate-800 px-1 py-0.5 rounded text-amber-300 font-mono">btag</code>, <code className="bg-slate-800 px-1 py-0.5 rounded text-amber-300 font-mono">ref</code>, <code className="bg-slate-800 px-1 py-0.5 rounded text-amber-300 font-mono">affid</code>) to unmask shadow marketing syndicates, review blogs, and influencer channels driving domestic users into this platform.
            </p>
          </div>

          <div className="flex flex-col items-start md:items-end gap-1.5 font-mono text-[11px]">
            <span className={`px-3 py-1 rounded-full font-bold border ${
              data.has_affiliate_traffic 
                ? "bg-amber-500/20 text-amber-300 border-amber-500/50" 
                : "bg-slate-700/50 text-slate-300 border-slate-600"
            }`}>
              ● {data.has_affiliate_traffic ? "AFFILIATE CAMPAIGN DETECTED" : "ORGANIC TRAFFIC ENTRY"}
            </span>
            <span className="text-slate-400 text-[10px]">
              Task #{data.task_id} · {data.domain}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Key Metrics Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Primary Promoter ID</span>
            <Megaphone className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-2 text-xl font-black text-slate-900 dark:text-white font-mono truncate" title={data.primary_affiliate_id || "None"}>
            {data.primary_affiliate_id ? `#${data.primary_affiliate_id}` : "Direct Ingress"}
          </div>
          <div className="mt-1 text-[11px] text-blue-600 dark:text-blue-400 font-medium">
            {data.primary_affiliate_id ? "Rev-Share Affiliate Account" : "No referral ID in entry URL"}
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Campaign Tracking Hash</span>
            <TrendingUp className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-2 text-sm font-black text-slate-900 dark:text-white font-mono truncate" title={data.campaign_signature || "None"}>
            {data.campaign_signature ? `${data.campaign_signature.slice(0, 16)}...` : "None"}
          </div>
          <div className="mt-1 text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">
            Dynamic Click Conversion Token
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Tracking Tags Found</span>
            <Radio className="w-4 h-4 text-purple-500" />
          </div>
          <div className="mt-2 text-xl font-black text-slate-900 dark:text-white font-mono">
            {data.total_tags_found}
          </div>
          <div className="mt-1 text-[11px] text-purple-600 dark:text-purple-400 font-medium">
            Ingress Query Signatures
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Shared Syndicate Cases</span>
            <Users className="w-4 h-4 text-rose-500" />
          </div>
          <div className="mt-2 text-xl font-black text-slate-900 dark:text-white font-mono">
            {data.total_shared_syndicate_targets}
          </div>
          <div className="mt-1 text-[11px] text-rose-600 dark:text-rose-400 font-medium">
            Other Complaints with Same Promoter
          </div>
        </Card>
      </div>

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
                  Audience &amp; Traffic Volume Intelligence
                </h3>
                <Badge variant="outline" className="text-[10px] bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300 font-mono">
                  SimilarWeb Ingress Telemetry
                </Badge>
                <Badge variant="outline" className="text-[10px] bg-amber-50 text-amber-700 dark:bg-amber-950/70 dark:text-amber-300 border-amber-300/80 dark:border-amber-800 font-mono font-semibold" title="Statistical benchmark projection based on domain tiering and empirical traffic modeling">
                  Modeled Estimate
                </Badge>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                Empirical benchmark estimates of monthly audience scale, promoter acquisition channels, and geographic concentration (statistical projection).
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
              <div className="text-xl font-black text-slate-900 dark:text-white font-mono">
                {data.audience_traffic_analysis.traffic_summary.monthly_visits}
              </div>
              <span className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold mt-0.5 block">
                Active Player Ingress
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Affiliate &amp; Referral Driver</span>
              <div className="text-xl font-black text-blue-600 dark:text-blue-400 font-mono">
                {data.audience_traffic_analysis.traffic_sources[0]?.share}%
              </div>
              <span className="text-[10px] text-blue-600 dark:text-blue-400 font-semibold mt-0.5 block">
                Driven by Marketing Promoters
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Primary Target Audience</span>
              <div className="text-xl font-black text-slate-900 dark:text-white font-mono flex items-center gap-1.5">
                <span>{data.audience_traffic_analysis.geography[0]?.flag}</span>
                <span>{data.audience_traffic_analysis.geography[0]?.share}%</span>
              </div>
              <span className="text-[10px] text-slate-500 font-semibold mt-0.5 block">
                {data.audience_traffic_analysis.geography[0]?.country} Concentration
              </span>
            </div>

            <div className="p-3.5 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-800">
              <span className="text-[11px] text-slate-400 block mb-1">Platform Engagement</span>
              <div className="text-xl font-black text-slate-900 dark:text-white font-mono">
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
                Traffic Ingress Sources Breakdown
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
                  <span className="text-xs font-black font-mono text-slate-900 dark:text-white pl-2">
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
                        <span className="text-[10px] text-slate-400">{geo.threat_level}</span>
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

            {/* Right: Top Referring Promoter Aggregators */}
            <div className="space-y-3">
              <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <Target className="w-3.5 h-3.5 text-slate-400" />
                Top Referring Promoter Ingress Domains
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

      {/* 3. Discovered Promoter & Affiliate Ingress Channels */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
        <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Identified Promoter Channels &amp; Distribution Ingress
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Reconstructed marketing channels driving user traffic into this wagering platform.
            </p>
          </div>
          <Badge variant="outline" className="text-xs font-mono">
            {data.promoter_channels.length} Ingress Channels Mapped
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
                <span className={`px-2 py-0.5 rounded text-[10px] font-extrabold uppercase ${
                  chan.risk_level === "Critical" 
                    ? "bg-rose-100 text-rose-700 dark:bg-rose-950 dark:text-rose-300" 
                    : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                }`}>
                  {chan.risk_level} Risk
                </span>
              </div>

              <div className="text-sm font-bold text-slate-900 dark:text-white font-mono break-all">
                {chan.identifier}
              </div>

              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">
                {chan.details}
              </p>

              <div className="pt-2 border-t border-slate-200/60 dark:border-slate-700/60 flex items-center justify-between text-[11px] text-slate-400 font-mono">
                <span>Evidence Key:</span>
                <code className="text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 px-1.5 py-0.5 rounded border border-slate-200 dark:border-slate-700 truncate max-w-[240px]">
                  {chan.evidence_key}
                </code>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* 4. Cross-Complaint Promoter Syndicate Correlation */}
      {data.shared_promoter_tasks.length > 0 && (
        <div className="bg-rose-50/50 dark:bg-rose-950/20 border border-rose-200/80 dark:border-rose-900/50 rounded-2xl p-6 shadow-xs space-y-4">
          <div className="flex items-center gap-2">
            <span className="p-1 rounded bg-rose-100 dark:bg-rose-900 text-rose-600 dark:text-rose-300 font-bold text-xs">
              <ShieldAlert className="w-4 h-4" />
            </span>
            <div>
              <h3 className="text-base font-bold text-rose-900 dark:text-rose-200">
                Syndicate Linkage: Cross-Complaint Promoter Sharing Detected
              </h3>
              <p className="text-xs text-rose-700 dark:text-rose-400 mt-0.5">
                The exact same promoter identifier (<code className="font-bold font-mono">#{data.primary_affiliate_id}</code>) was used to acquire players for other targets in your database:
              </p>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-rose-200 dark:border-rose-900/60 bg-white dark:bg-slate-900">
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
          Promoter Financial Payout &amp; Commission Profile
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
