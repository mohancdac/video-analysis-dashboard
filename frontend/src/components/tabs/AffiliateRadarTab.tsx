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
  Users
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
