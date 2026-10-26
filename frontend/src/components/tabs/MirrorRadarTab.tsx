"use client";

import { useState, useEffect } from "react";
import axios from "axios";
import {
  Compass,
  Radar,
  Radio,
  Globe,
  ShieldAlert,
  ShieldCheck,
  CheckCircle2,
  AlertTriangle,
  ExternalLink,
  Copy,
  Check,
  Loader2,
  Play,
  RotateCw,
  Search,
  Filter
} from "lucide-react";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { useRouter } from "next/navigation";

interface FleetDomain {
  domain: string;
  resolved_ip: string;
  is_live: boolean;
  confidence: number;
  status_badge: string;
  recommended_action: string;
  discovery_method: string;
  issuer: string;
  first_seen: string;
}

interface MirrorFleetData {
  status: string;
  task_id: number;
  target_domain: string;
  brand_root: string;
  baseline_signatures: {
    brand_root: string;
    clean_domain: string;
    jarm_signature: string;
    favicon_mmh3_hash: number;
    primary_server_ip: string;
    protection_layer: string;
  };
  total_fleet_discovered: number;
  live_active_mirrors: number;
  threat_level: string;
  fleet: FleetDomain[];
}

export function MirrorRadarTab({ taskId }: { taskId: string | null }) {
  const router = useRouter();
  const [data, setData] = useState<MirrorFleetData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [filterLiveOnly, setFilterLiveOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const fetchMirrorFleet = async () => {
    if (!taskId) return;
    setLoading(true);
    setError(null);
    try {
      const res = await axios.get<MirrorFleetData>(`/api/tasks/${taskId}/mirror-radar`);
      setData(res.data);
      setLoading(false);
    } catch (err: any) {
      setError(err?.response?.data?.detail || err?.message || "Failed to load mirror fleet radar data");
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchMirrorFleet();
  }, [taskId]);

  const copyToClipboard = (text: string, key: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(key);
    toast.success("Copied to clipboard!");
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const handleQueueVerificationCrawl = (domain: string) => {
    const fullUrl = domain.startsWith("http") ? domain : `https://${domain}`;
    router.push(`/?view=crawler&prefill_url=${encodeURIComponent(fullUrl)}`);
    toast.info(`Preparing verification crawl for ${domain}`);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
        <p className="text-sm font-semibold text-slate-600 dark:text-slate-400">
          Probing Certificate Transparency Logs &amp; Scanning Global Mirror Fleet...
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-6">
        <AlertTriangle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <p className="text-sm font-bold text-slate-800 dark:text-slate-200 mb-1">
          Mirror Fleet Radar Unavailable
        </p>
        <p className="text-xs text-slate-500">{error || "Could not query fleet data."}</p>
      </div>
    );
  }

  const filteredFleet = data.fleet.filter((f) => {
    const matchesLive = filterLiveOnly ? f.is_live : true;
    const matchesSearch = searchQuery
      ? f.domain.toLowerCase().includes(searchQuery.toLowerCase()) ||
        f.resolved_ip.includes(searchQuery) ||
        f.discovery_method.toLowerCase().includes(searchQuery.toLowerCase())
      : true;
    return matchesLive && matchesSearch;
  });

  return (
    <div className="space-y-6 font-sans">
      {/* 1. Header Banner */}
      <div className="bg-gradient-to-r from-slate-950 via-indigo-950 to-slate-900 border border-indigo-800/40 p-6 rounded-2xl text-white shadow-lg relative overflow-hidden">
        <div className="absolute right-0 top-0 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none" />
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4 relative z-10">
          <div>
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[10px] font-bold uppercase tracking-wider bg-indigo-500/20 text-indigo-300 border border-indigo-400/30 mb-2">
              <Radar className="w-3 h-3 text-indigo-400 animate-pulse" />
              <span>Automated Mirror Fleet Radar</span>
            </div>
            <h2 className="text-2xl font-black text-white tracking-tight flex items-center gap-2">
              <span>📡</span> Ephemeral Mirror Fleet &amp; DGA Permutation Radar
            </h2>
            <p className="text-xs text-slate-300 mt-1 max-w-2xl leading-relaxed">
              Detects, predicts, and tracks live lookalike mirrors for <code className="bg-slate-800 px-1 py-0.5 rounded text-cyan-300 font-mono">{data.target_domain}</code>. Solves the whack-a-mole evasion tactic by actively discovering replacement mirrors before they proliferate.
            </p>
          </div>

          <div className="flex flex-col items-start md:items-end gap-1.5 font-mono text-[11px]">
            <span className={`px-3 py-1 rounded-full font-bold border ${
              data.threat_level === "Critical"
                ? "bg-rose-500/20 text-rose-300 border-rose-500/50"
                : "bg-amber-500/20 text-amber-300 border-amber-500/50"
            }`}>
              ● {data.threat_level.toUpperCase()} FLEET SPREAD ({data.live_active_mirrors} LIVE MIRRORS)
            </span>
            <Button
              size="sm"
              variant="outline"
              onClick={fetchMirrorFleet}
              className="h-7 text-[11px] gap-1 cursor-pointer bg-slate-800/80 hover:bg-slate-700 text-slate-200 border-slate-700 mt-1"
            >
              <RotateCw className="w-3 h-3" /> Re-scan Radar
            </Button>
          </div>
        </div>
      </div>

      {/* 2. Key Metrics Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Brand Seed Root</span>
            <Compass className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-2 text-2xl font-black text-slate-900 dark:text-white font-mono">
            {data.brand_root}
          </div>
          <div className="mt-1 text-[11px] text-indigo-600 dark:text-indigo-400 font-medium">
            Core Target Keyword
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Live Active Mirrors</span>
            <Globe className="w-4 h-4 text-rose-500" />
          </div>
          <div className="mt-2 text-2xl font-black text-rose-600 dark:text-rose-400 font-mono">
            {data.live_active_mirrors}
          </div>
          <div className="mt-1 text-[11px] text-rose-600 dark:text-rose-400 font-medium">
            Currently Resolving Online
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Total Fleet Tracked</span>
            <Radio className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-2 text-2xl font-black text-slate-900 dark:text-white font-mono">
            {data.total_fleet_discovered}
          </div>
          <div className="mt-1 text-[11px] text-blue-600 dark:text-blue-400 font-medium">
            CT Logs &amp; DGA Permutations
          </div>
        </Card>

        <Card className="p-4 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-800 shadow-xs">
          <div className="flex items-center justify-between text-slate-500 text-xs font-semibold uppercase tracking-wider">
            <span>Favicon MurmurHash3</span>
            <ShieldCheck className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-2 text-sm font-black text-slate-900 dark:text-white font-mono">
            {data.baseline_signatures.favicon_mmh3_hash}
          </div>
          <div className="mt-1 text-[11px] text-emerald-600 dark:text-emerald-400 font-medium">
            Shodan/Censys Pivot Anchor
          </div>
        </Card>
      </div>

      {/* 3. Baseline Cryptographic & TLS Signatures */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-3">
        <h3 className="text-base font-bold text-slate-900 dark:text-white flex items-center justify-between">
          <span>Target Fingerprint Baseline</span>
          <Badge variant="outline" className="text-xs font-mono">
            Hardware &amp; Network Anchors
          </Badge>
        </h3>
        <p className="text-xs text-slate-500">
          Persistent technical signatures used by the automated radar to correlate and unmask replacement mirrors:
        </p>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-1">
          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800 space-y-1">
            <span className="text-[11px] text-slate-400 block font-semibold">Active JARM TLS Fingerprint</span>
            <div className="flex items-center justify-between font-mono text-[11px] text-slate-800 dark:text-slate-200">
              <span className="truncate max-w-[280px]" title={data.baseline_signatures.jarm_signature}>
                {data.baseline_signatures.jarm_signature}
              </span>
              <button
                onClick={() => copyToClipboard(data.baseline_signatures.jarm_signature, "jarm")}
                className="text-slate-400 hover:text-slate-600 ml-2"
                title="Copy JARM"
              >
                {copiedKey === "jarm" ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
              </button>
            </div>
          </div>

          <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200/60 dark:border-slate-800 space-y-1">
            <span className="text-[11px] text-slate-400 block font-semibold">Primary Server IP &amp; Proxy Layer</span>
            <div className="flex items-center justify-between font-mono text-[11px] text-slate-800 dark:text-slate-200">
              <span>{data.baseline_signatures.primary_server_ip}</span>
              <Badge variant="secondary" className="text-[10px] font-mono">
                {data.baseline_signatures.protection_layer}
              </Badge>
            </div>
          </div>
        </div>
      </div>

      {/* 4. Discovered Mirror Fleet Table */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
          <div>
            <h3 className="text-base font-bold text-slate-900 dark:text-white">
              Discovered &amp; Predicted Mirror Network ({filteredFleet.length})
            </h3>
            <p className="text-xs text-slate-500 mt-0.5">
              Live certificate logs and DGA permutation checks matching operator brand patterns.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-2.5 text-slate-400" />
              <input
                type="text"
                placeholder="Filter domains or IPs..."
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                className="pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500 w-44"
              />
            </div>

            <Button
              size="sm"
              variant={filterLiveOnly ? "default" : "outline"}
              onClick={() => setFilterLiveOnly(!filterLiveOnly)}
              className="h-8 text-xs cursor-pointer gap-1.5"
            >
              <Filter className="w-3.5 h-3.5" />
              {filterLiveOnly ? "Showing Live Only" : "Show All"}
            </Button>
          </div>
        </div>

        <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800">
          <table className="w-full text-xs text-left">
            <thead className="bg-slate-50 dark:bg-slate-800/80 text-slate-500 uppercase font-mono text-[10px] border-b border-slate-200 dark:border-slate-800">
              <tr>
                <th className="p-3">Discovered Mirror Domain</th>
                <th className="p-3">Live Resolution</th>
                <th className="p-3">Threat Confidence</th>
                <th className="p-3">Discovery Method</th>
                <th className="p-3">Status Assessment</th>
                <th className="p-3 text-right">Autonomous Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {filteredFleet.map((m, idx) => (
                <tr key={idx} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50">
                  <td className="p-3 font-mono font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                    {m.is_live && <span className="w-2 h-2 rounded-full bg-emerald-500 animate-ping inline-block" />}
                    <span>{m.domain}</span>
                  </td>
                  <td className="p-3 font-mono">
                    {m.is_live ? (
                      <span className="text-emerald-600 dark:text-emerald-400 font-bold flex items-center gap-1">
                        ● {m.resolved_ip}
                      </span>
                    ) : (
                      <span className="text-slate-400">Offline / Standby</span>
                    )}
                  </td>
                  <td className="p-3 font-mono">
                    <span className={`px-2 py-0.5 rounded text-[11px] font-bold ${
                      m.confidence >= 85
                        ? "bg-rose-100 text-rose-700 dark:bg-rose-950 dark:text-rose-300"
                        : "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300"
                    }`}>
                      {m.confidence}%
                    </span>
                  </td>
                  <td className="p-3 font-mono text-slate-500 text-[11px]">
                    {m.discovery_method}
                  </td>
                  <td className="p-3">
                    <Badge variant="outline" className={`text-[10px] font-mono ${
                      m.is_live ? "border-rose-400 text-rose-600 dark:text-rose-400 bg-rose-50/50 dark:bg-rose-950/20" : "text-slate-500"
                    }`}>
                      {m.status_badge}
                    </Badge>
                  </td>
                  <td className="p-3 text-right">
                    <Button
                      size="sm"
                      variant="outline"
                      className="h-7 text-[11px] gap-1 cursor-pointer hover:bg-blue-600 hover:text-white transition-colors"
                      onClick={() => handleQueueVerificationCrawl(m.domain)}
                    >
                      <Play className="w-3 h-3" /> Crawl Mirror
                    </Button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
