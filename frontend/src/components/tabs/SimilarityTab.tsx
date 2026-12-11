import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import axios from "axios";
import ReactECharts from "echarts-for-react";
import {
  Loader2,
  Network,
  Fingerprint,
  Layers,
  Globe,
  ChevronDown,
  ChevronRight,
  Share2,
  SlidersHorizontal,
  RotateCcw,
  Maximize2,
  Table,
  Info,
  ExternalLink,
  Download,
  FileText,
  User,
  Cpu,
  type LucideIcon,
} from "lucide-react";

// Backend: GET /tasks/{id}/similarity (similarity_check/pipeline.py task_report)
type Evidence = { kind: string; group: string; layer: string; p: number; detail: string | string[] };
type Similar = {
  domain: string;
  title: string | null;
  tier: string;
  operator_score: number;
  template_score: number;
  evidence: Evidence[];
};
type Parameter = {
  kind: string;
  group: string;
  layer: string;
  weight: number;
  count: number;
  values: { value: string; platform: boolean }[];
};

type GraphNode = {
  id: string;
  domain: string;
  title: string;
  is_target: boolean;
  tier: string;
  operator_score: number;
  template_score: number;
};

type GraphEdge = {
  source: string;
  target: string;
  tier: string;
  operator_score: number;
  template_score: number;
  evidence: Evidence[];
};

type Report = {
  status: string;
  detail?: string;
  site?: { domain: string; title: string | null; aliases: string[] };
  sites_in_db?: number;
  similar?: Similar[];
  parameters?: Parameter[];
  graph?: {
    nodes: GraphNode[];
    edges: GraphEdge[];
  };
};

const TIERS: Record<string, { label: string; cls: string; color: string }> = {
  target: { label: "Target Domain", cls: "bg-indigo-100 text-indigo-800 border-indigo-300", color: "#6366f1" },
  mirror: { label: "Mirror (same website)", cls: "bg-violet-100 text-violet-800 border-violet-200", color: "#8b5cf6" },
  likely_same_operator: { label: "Likely same technical", cls: "bg-red-100 text-red-800 border-red-200", color: "#ef4444" },
  possible_link: { label: "Possible link", cls: "bg-amber-100 text-amber-800 border-amber-200", color: "#f59e0b" },
  same_template: { label: "Same UI similarity", cls: "bg-sky-100 text-sky-800 border-sky-200", color: "#0ea5e9" },
  weak: { label: "Weak clue", cls: "bg-slate-100 text-slate-600 border-slate-200", color: "#94a3b8" },
  none: { label: "None", cls: "bg-slate-50 text-slate-400 border-slate-200", color: "#cbd5e1" },
};

const TIER_ORDER = ["mirror", "likely_same_operator", "possible_link", "same_template", "weak", "none"];

const WAITING: Record<string, string> = {
  crawling: "The crawl is still running. The similarity check starts as soon as it finishes.",
  pending: "Comparing this website with every website in the database...",
  no_capture: "No collector data for this task. The similarity check needs COLLECTOR_ENABLED=1 when the crawl runs.",
  empty: "The crawl never loaded a page, so there is nothing to compare.",
  unavailable: "The similarity database is not reachable.",
};

const pct = (x: number) => `${Math.round(x * 100)}%`;

export function SimilarityTab({ taskId }: { taskId: string | null }) {
  const [report, setReport] = useState<Report | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [showOwnerLinks, setShowOwnerLinks] = useState(true);
  const [showSoftwareLinks, setShowSoftwareLinks] = useState(true);
  // weak links are ~75% of edges (near-clique) and freeze the force layout; opt-in via the dropdown
  const [minTier, setMinTier] = useState<string>("same_template");
  const [viewMode, setViewMode] = useState<"all" | "graph" | "table">("all");
  const [graphKey, setGraphKey] = useState(1);
  const chartRef = useRef<any>(null);

  useEffect(() => {
    if (!taskId) return;
    let stop = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const res = await axios.get(`/api/tasks/${taskId}/similarity`);
        if (!stop) setReport(res.data);
        if (["ready", "empty", "no_capture"].includes(res.data.status)) return;
      } catch (err) {
        const data = axios.isAxiosError(err) ? err.response?.data : null;
        if (!stop) setReport(data?.status ? data : { status: "unavailable" });
      }
      if (!stop) timer = setTimeout(load, 5000);
    };
    load();
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [taskId]);

  const targetDomain = report?.site?.domain || "";
  const similar = report?.similar || [];
  const shown = similar.filter((s) => s.tier !== "weak");
  const weakCount = similar.length - shown.length;
  const bestOwner = similar.reduce<Similar | null>((b, s) => (!b || s.operator_score > b.operator_score ? s : b), null);
  const bestSoftware = similar.reduce<Similar | null>((b, s) => (!b || s.template_score > b.template_score ? s : b), null);
  const params = report?.parameters || [];

  // Build or fall back graph elements
  const graphNodes = useMemo(() => {
    if (report?.graph?.nodes && report.graph.nodes.length > 0) {
      return report.graph.nodes;
    }
    if (!targetDomain) return [];
    // Fallback if backend hasn't generated graph
    const nodes: GraphNode[] = [
      {
        id: targetDomain,
        domain: targetDomain,
        title: report?.site?.title || "",
        is_target: true,
        tier: "target",
        operator_score: 1,
        template_score: 1,
      },
    ];
    for (const s of similar) {
      nodes.push({
        id: s.domain,
        domain: s.domain,
        title: s.title || "",
        is_target: false,
        tier: s.tier,
        operator_score: s.operator_score,
        template_score: s.template_score,
      });
    }
    return nodes;
  }, [report, targetDomain, similar]);

  const graphEdges = useMemo(() => {
    if (report?.graph?.edges && report.graph.edges.length > 0) {
      return report.graph.edges;
    }
    if (!targetDomain) return [];
    // Fallback star graph
    return similar.map((s) => ({
      source: targetDomain,
      target: s.domain,
      tier: s.tier,
      operator_score: s.operator_score,
      template_score: s.template_score,
      evidence: s.evidence,
    }));
  }, [report, targetDomain, similar]);

  // Build ECharts Force Graph Option
  const graphOption = useMemo(() => {
    if (!targetDomain || graphNodes.length === 0) return null;

    const minTierIndex = TIER_ORDER.indexOf(minTier);
    const allowedTiers = new Set(TIER_ORDER.slice(0, minTierIndex + 1));

    // Filter edges
    const filteredEdges = graphEdges.filter((e) => {
      if (!allowedTiers.has(e.tier)) return false;
      const isOwner = e.operator_score >= 0.1 || e.tier === "mirror" || e.tier === "likely_same_operator";
      const isSoftware = e.template_score >= 0.1 || e.tier === "same_template";
      if (!showOwnerLinks && isOwner && !isSoftware) return false;
      if (!showSoftwareLinks && isSoftware && !isOwner) return false;
      if (!showOwnerLinks && !showSoftwareLinks) return false;
      return true;
    });

    // Visible nodes: target node + nodes touched by filtered edges (or all nodes if single/no edges)
    const activeDomains = new Set<string>([targetDomain]);
    for (const e of filteredEdges) {
      activeDomains.add(e.source);
      activeDomains.add(e.target);
    }

    const filteredNodes = graphNodes.filter((n) => activeDomains.has(n.domain));

    const echartsNodes = filteredNodes.map((n) => {
      const isTarget = n.is_target;
      const maxScore = Math.max(n.operator_score, n.template_score);
      const tierColor = TIERS[n.tier]?.color || "#94a3b8";

      return {
        id: n.domain,
        name: n.domain,
        symbolSize: isTarget ? 50 : Math.max(30, Math.min(46, 28 + Math.round(maxScore * 16))),
        itemStyle: {
          color: isTarget ? "#4338ca" : tierColor,
          borderColor: isTarget ? "#ffffff" : "#ffffff",
          borderWidth: isTarget ? 3 : 2,
        },
        label: {
          show: true,
          position: "bottom",
          distance: 6,
          color: "#1e293b",
          fontSize: isTarget ? 12 : 11,
          fontWeight: isTarget ? "bold" : "normal",
          backgroundColor: "rgba(255, 255, 255, 0.9)",
          borderColor: isTarget ? "#c7d2fe" : "#e2e8f0",
          borderWidth: 1,
          borderRadius: 4,
          padding: [2, 6],
        },
        data: n,
      };
    });

    const echartsLinks = filteredEdges.map((e) => {
      const isOwner = e.operator_score >= 0.1 || e.tier === "mirror" || e.tier === "likely_same_operator";
      const edgeColor = TIERS[e.tier]?.color || "#cbd5e1";
      const edgeScore = Math.max(e.operator_score, e.template_score);

      return {
        source: e.source,
        target: e.target,
        lineStyle: {
          width: Math.max(1.8, Math.min(6, 1.2 + 4.8 * edgeScore)),
          color: edgeColor,
          type: isOwner ? "solid" : "dashed",
          opacity: 0.85,
          curveness: 0.1,
        },
        data: e,
      };
    });

    return {
      backgroundColor: "transparent",
      animation: false, // no transitions on load, filter changes or hover — draw once
      tooltip: {
        trigger: "item",
        backgroundColor: "rgba(15, 23, 42, 0.96)",
        borderColor: "#334155",
        borderWidth: 1,
        borderRadius: 8,
        padding: [10, 14],
        textStyle: { color: "#f8fafc", fontSize: 12 },
        formatter: (params: any) => {
          if (params.dataType === "node") {
            const d = params.data.data as GraphNode;
            if (d.is_target) {
              return `
                <div style="font-weight: 700; color: #818cf8; margin-bottom: 4px; font-size: 13px;">🎯 TARGET WEBSITE UNDER ANALYSIS</div>
                <div style="font-size: 14px; font-weight: 700; color: #fff;">${d.domain}</div>
                ${d.title ? `<div style="color: #94a3b8; font-size: 11px; margin-top: 3px;">${d.title}</div>` : ""}
                <div style="margin-top: 6px; font-size: 11px; color: #cbd5e1;">Central hub connected to detected sister domains.</div>
              `;
            }
            const tierInfo = TIERS[d.tier] || TIERS.none;
            return `
              <div style="display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 4px;">
                <span style="font-weight: 700; font-size: 13px; color: #fff;">${d.domain}</span>
                <span style="font-size: 10px; font-weight: 600; padding: 2px 6px; border-radius: 9999px; background: rgba(255,255,255,0.15); color: #fff;">${tierInfo.label}</span>
              </div>
              ${d.title ? `<div style="color: #94a3b8; font-size: 11px; margin-bottom: 6px;">${d.title}</div>` : ""}
              <div style="display: grid; grid-template-columns: 1fr 1fr; gap: 8px; font-size: 11px; padding: 6px 0; border-top: 1px solid rgba(255,255,255,0.1);">
                <div><span style="color: #f87171;">Same Technical:</span> <b>${pct(d.operator_score)}</b></div>
                <div><span style="color: #38bdf8;">Same UI Similarity:</span> <b>${pct(d.template_score)}</b></div>
              </div>
              <div style="margin-top: 6px; font-size: 10px; color: #94a3b8; font-style: italic;">👉 Click node to expand evidence details below</div>
            `;
          } else if (params.dataType === "edge") {
            const e = params.data.data as GraphEdge;
            const tierInfo = TIERS[e.tier] || TIERS.none;
            const topClues = (e.evidence || [])
              .slice(0, 4)
              .map((ev: any) => {
                const val = Array.isArray(ev.detail) ? ev.detail.join(", ") : ev.detail;
                return `<div style="font-size: 10px; color: #e2e8f0; margin-top: 2px;"><span style="color: #94a3b8;">${ev.kind}:</span> ${val}</div>`;
              })
              .join("");

            return `
              <div style="font-weight: 700; font-size: 12px; color: #fff; margin-bottom: 4px;">
                ${e.source} ↔ ${e.target}
              </div>
              <div style="display: flex; gap: 6px; align-items: center; margin-bottom: 6px;">
                <span style="font-size: 10px; padding: 2px 6px; border-radius: 4px; background: rgba(255,255,255,0.15); font-weight: 600;">${tierInfo.label}</span>
                <span style="font-size: 11px; color: #f87171;">Technical: ${pct(e.operator_score)}</span>
                <span style="font-size: 11px; color: #38bdf8;">UI Similarity: ${pct(e.template_score)}</span>
              </div>
              ${topClues ? `<div style="border-top: 1px solid rgba(255,255,255,0.1); padding-top: 4px;"><div style="font-size: 10px; color: #94a3b8; font-weight: 600;">KEY EVIDENCE:</div>${topClues}</div>` : ""}
            `;
          }
        },
      },
      series: [
        {
          type: "graph",
          layout: "force",
          roam: true,
          // dragging re-runs the force simulation for every node on each mouse move; pan/zoom via roam instead
          draggable: false,
          // settle the layout in one synchronous pass instead of ~500 animated repaints
          layoutAnimation: false,
          force: {
            repulsion: filteredNodes.length > 5 ? 300 : 450,
            edgeLength: filteredNodes.length > 5 ? [90, 160] : [130, 220],
            gravity: 0.15,
            friction: 0.75,
          },
          data: echartsNodes,
          links: echartsLinks,
          emphasis: {
            focus: "adjacency",
            lineStyle: {
              width: 5,
            },
          },
        },
      ],
    };
  }, [targetDomain, graphNodes, graphEdges, minTier, showOwnerLinks, showSoftwareLinks]);

  const onChartClick = (params: any) => {
    if (params.dataType === "node") {
      const domain = params.data?.data?.domain;
      if (domain && domain !== targetDomain) {
        setOpen(domain);
        const el = document.getElementById(`similar-row-${domain}`);
        if (el) {
          el.scrollIntoView({ behavior: "smooth", block: "center" });
        }
      }
    }
  };

  if (!report) {
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center">
        <Loader2 className="w-4 h-4 animate-spin" /> Loading similarity...
      </div>
    );
  }
  if (report.status !== "ready" || !report.site) {
    const busy = report.status === "crawling" || report.status === "pending";
    return (
      <div className="flex items-center gap-2 text-sm text-slate-500 py-10 justify-center">
        {busy && <Loader2 className="w-4 h-4 animate-spin" />}
        {WAITING[report.status] || report.detail || report.status}
      </div>
    );
  }

  return (
    <div className="space-y-8 font-['Inter']">
      {/* Top Banner with Direct Standalone DOCX Download */}
      <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 p-4 rounded-xl bg-slate-900 text-white shadow-sm">
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <span className="px-2 py-0.5 rounded text-[10px] font-semibold tracking-wide uppercase bg-indigo-500/20 text-indigo-300 border border-indigo-500/30">
              Similarity & Infrastructure Check
            </span>
            <span className="text-xs text-slate-400">
              Target: <strong className="text-slate-200">{report.site.domain}</strong>
            </span>
          </div>
          <p className="text-xs text-slate-400">
            Cross-compares DOM parameters, tracking IDs, shared payment accounts, and bundle hashes across {Math.max((report.sites_in_db || 1) - 1, 0)} reference websites.
          </p>
        </div>
        <div className="flex items-center gap-2.5 shrink-0">
          <a
            href={`/api/tasks/${taskId}/report/similarity-docx`}
            download
            className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 active:bg-indigo-700 text-white font-medium text-xs shadow-xs transition cursor-pointer"
            title="Download Standalone Detailed Similarity Report (.docx) with complete evidence matrices"
          >
            <Download className="w-4 h-4" />
            <span>Detailed Similarity Report (.docx)</span>
          </a>
        </div>
      </div>

      {/* Stat Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <StatCard
          Icon={Globe}
          title="Website"
          value={report.site.domain}
          sub={report.site.aliases.length ? `also: ${report.site.aliases.join(", ")}` : report.site.title || ""}
        />
        <StatCard
          Icon={Fingerprint}
          title="Best technical match"
          value={bestOwner ? pct(bestOwner.operator_score) : "0%"}
          sub={bestOwner && bestOwner.operator_score > 0 ? bestOwner.domain : "no shared technical clues"}
        />
        <StatCard
          Icon={Layers}
          title="Best UI similarity match"
          value={bestSoftware ? pct(bestSoftware.template_score) : "0%"}
          sub={bestSoftware && bestSoftware.template_score > 0 ? bestSoftware.domain : "no shared UI similarity clues"}
        />
        <StatCard
          Icon={Network}
          title="Compared against"
          value={`${Math.max((report.sites_in_db || 1) - 1, 0)}`}
          sub="other websites in the database"
        />
      </div>

      {/* Interactive Network Graph Feature */}
      <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden">
        {/* Graph Header & Controls */}
        <div className="p-4 border-b border-slate-200 bg-slate-50/60 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-2">
            <Share2 className="w-5 h-5 text-indigo-600" />
            <div>
              <div className="font-semibold text-slate-900 text-sm flex items-center gap-2">
                Similarity & Network Graph
                <span className="text-[11px] font-mono font-medium px-2 py-0.5 rounded-full bg-indigo-100 text-indigo-700 border border-indigo-200">
                  {graphNodes.length} {graphNodes.length === 1 ? "Node" : "Nodes"} · {graphEdges.length} Links
                </span>
              </div>
              <div className="text-[11px] text-slate-500">
                Network graph showing connected websites, shared payment accounts, and technical links
              </div>
            </div>
          </div>

          {/* Right Toolbar Controls */}
          <div className="flex flex-wrap items-center gap-3 text-xs">
            {/* View Mode Toggle */}
            <div className="flex items-center rounded-lg border border-slate-200 bg-white p-0.5 shadow-xs">
              <button
                onClick={() => setViewMode("all")}
                className={`px-2.5 py-1 rounded text-xs font-medium transition ${
                  viewMode === "all" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Split View
              </button>
              <button
                onClick={() => setViewMode("graph")}
                className={`px-2.5 py-1 rounded text-xs font-medium transition ${
                  viewMode === "graph" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Graph Focus
              </button>
              <button
                onClick={() => setViewMode("table")}
                className={`px-2.5 py-1 rounded text-xs font-medium transition ${
                  viewMode === "table" ? "bg-indigo-600 text-white shadow-xs" : "text-slate-600 hover:text-slate-900"
                }`}
              >
                Table Focus
              </button>
            </div>

            {/* Technical Links Toggle */}
            <label className="flex items-center gap-1.5 cursor-pointer text-slate-700 font-medium">
              <input
                type="checkbox"
                checked={showOwnerLinks}
                onChange={(e) => setShowOwnerLinks(e.target.checked)}
                className="rounded border-slate-300 text-red-600 focus:ring-red-500"
              />
              <span className="w-2.5 h-0.5 bg-red-500 inline-block"></span>
              Technical links
            </label>

            {/* UI Similarity Links Toggle */}
            <label className="flex items-center gap-1.5 cursor-pointer text-slate-700 font-medium">
              <input
                type="checkbox"
                checked={showSoftwareLinks}
                onChange={(e) => setShowSoftwareLinks(e.target.checked)}
                className="rounded border-slate-300 text-sky-600 focus:ring-sky-500"
              />
              <span className="w-2.5 h-0.5 border-t border-dashed border-sky-500 inline-block"></span>
              UI Similarity links
            </label>

            {/* Tier Filter */}
            <div className="flex items-center gap-1 text-slate-600">
              <SlidersHorizontal className="w-3.5 h-3.5 text-slate-400" />
              <span>Down to:</span>
              <select
                value={minTier}
                onChange={(e) => setMinTier(e.target.value)}
                className="border border-slate-200 rounded px-1.5 py-0.5 text-xs bg-white text-slate-800 focus:outline-indigo-500"
              >
                {TIER_ORDER.slice(0, -1).map((t) => (
                  <option key={t} value={t}>
                    {TIERS[t].label}
                  </option>
                ))}
              </select>
            </div>

            {/* Reset Zoom */}
            <button
              onClick={() => setGraphKey((k) => k + 1)}
              title="Reset Zoom & Re-center"
              className="p-1 rounded border border-slate-200 bg-white hover:bg-slate-100 text-slate-600"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>

        {/* Graph Canvas Container */}
        {viewMode !== "table" && (
          <div className="relative bg-radial from-slate-50 via-white to-slate-100/60 p-2">
            {graphOption && graphNodes.length > 1 ? (
              <ReactECharts
                key={graphKey}
                ref={chartRef}
                option={graphOption}
                style={{ height: "460px", width: "100%" }}
                onEvents={{ click: onChartClick }}
              />
            ) : (
              <div className="h-64 flex flex-col items-center justify-center text-center p-6 text-slate-500">
                <Network className="w-10 h-10 text-slate-300 mb-2" />
                <div className="font-semibold text-slate-700 text-sm">Single Isolated Target Website</div>
                <div className="text-xs text-slate-400 max-w-md mt-1">
                  No confirmed sister websites or mirror infrastructure were detected for{" "}
                  <code className="text-indigo-600 font-semibold">{targetDomain}</code> with current filters.
                </div>
              </div>
            )}

            {/* Graph Legend & Explanatory Footer */}
            <div className="px-4 py-2 border-t border-slate-100 bg-white/80 backdrop-blur-xs flex flex-wrap items-center justify-between text-[11px] text-slate-500 gap-2">
              <div className="flex flex-wrap items-center gap-3">
                <span className="font-semibold text-slate-600">Verdicts:</span>
                <span className="flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full bg-indigo-600"></span> Target
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full bg-violet-500"></span> Mirror
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full bg-red-500"></span> Likely Technical
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full bg-amber-500"></span> Possible Link
                </span>
                <span className="flex items-center gap-1">
                  <span className="w-2.5 h-2.5 rounded-full bg-sky-500"></span> Same UI Similarity
                </span>
              </div>
              <div className="text-slate-400 italic">
                Scroll to zoom · Drag nodes to reposition · Click any sister node to inspect evidence below
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Similar Websites Evidence Table */}
      {viewMode !== "graph" && (
        <div>
          <div className="section-header flex items-center justify-between mb-3">
            <div className="flex items-center gap-2">
              <Network className="w-4 h-4 text-slate-400" />
              <span>Similar websites list & evidence</span>
              {shown.length > 0 && (
                <span className="text-xs text-slate-500 font-normal ml-2">
                  ({shown.length} {shown.length === 1 ? "match" : "matches"} found)
                </span>
              )}
            </div>
            <a
              href={`/api/tasks/${taskId}/report/similarity-docx`}
              download
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-slate-200 hover:border-indigo-300 bg-white hover:bg-indigo-50/50 text-indigo-700 text-xs font-medium shadow-2xs transition cursor-pointer"
              title="Download Standalone Detailed Similarity Report (.docx)"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Detailed Report (.docx)</span>
            </a>
          </div>

          {shown.length === 0 ? (
            <div className="bg-white border border-slate-200 rounded-xl p-5 text-sm text-slate-500">
              No related website found{weakCount ? ` (${weakCount} weak match${weakCount > 1 ? "es" : ""} hidden)` : ""}.
            </div>
          ) : (
            <div className="bg-white border border-slate-200 rounded-xl shadow-sm overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-[11px] uppercase tracking-wider text-slate-500 border-b border-slate-200 bg-slate-50/50">
                  <tr>
                    <th className="text-left p-3 w-6"></th>
                    <th className="text-left p-3">Website</th>
                    <th className="text-left p-3">Verdict</th>
                    <th className="text-right p-3">Same technical</th>
                    <th className="text-right p-3">Same UI similarity</th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((s) => (
                    <Fragment key={s.domain}>
                      <tr
                        id={`similar-row-${s.domain}`}
                        className={`border-b border-slate-100 hover:bg-slate-50 cursor-pointer transition ${
                          open === s.domain ? "bg-indigo-50/40" : ""
                        }`}
                        onClick={() => setOpen(open === s.domain ? null : s.domain)}
                      >
                        <td className="p-3 text-slate-400">
                          {open === s.domain ? (
                            <ChevronDown className="w-4 h-4 text-indigo-600" />
                          ) : (
                            <ChevronRight className="w-4 h-4" />
                          )}
                        </td>
                        <td className="p-3">
                          <div className="font-semibold text-slate-900 flex items-center gap-2">
                            {s.domain}
                            {open === s.domain && (
                              <span className="text-[10px] bg-indigo-100 text-indigo-700 px-1.5 py-0.2 rounded font-mono">
                                Selected
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-slate-500">{s.title}</div>
                        </td>
                        <td className="p-3">
                          <TierBadge tier={s.tier} />
                        </td>
                        <td className="p-3 text-right">
                          <Score value={s.operator_score} color="bg-red-500" />
                        </td>
                        <td className="p-3 text-right">
                          <Score value={s.template_score} color="bg-sky-500" />
                        </td>
                      </tr>
                      {open === s.domain && (
                        <tr className="bg-slate-50/90 border-b border-slate-100">
                          <td></td>
                          <td colSpan={4} className="p-4">
                            <div className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider mb-2 flex items-center gap-1.5">
                              <Info className="w-3.5 h-3.5 text-indigo-500" />
                              Evidence Matrix for {s.domain} (strongest first)
                            </div>
                            <div className="space-y-1.5 bg-white border border-slate-200 rounded-lg p-3 shadow-2xs">
                              {s.evidence.map((e, i) => (
                                <div key={i} className="flex items-start gap-3 text-xs py-0.5">
                                  <span
                                    className={`shrink-0 w-20 font-semibold inline-flex items-center gap-1 ${
                                      e.group === "operator" ? "text-red-700 dark:text-red-400" : "text-sky-700 dark:text-sky-400"
                                    }`}
                                  >
                                    {e.group === "operator" ? (
                                      <>
                                        <User className="w-3 h-3" />
                                        <span>Technical</span>
                                      </>
                                    ) : (
                                      <>
                                        <Cpu className="w-3 h-3" />
                                        <span>UI Similarity</span>
                                      </>
                                    )}
                                  </span>
                                  <span className="shrink-0 w-24 font-mono text-slate-700 bg-slate-100 px-1.5 py-0.5 rounded text-[11px]">
                                    {e.kind}
                                  </span>
                                  <span className="shrink-0 w-12 text-right font-medium text-slate-600">
                                    {pct(e.p)}
                                  </span>
                                  <span className="text-slate-700 break-all">
                                    {Array.isArray(e.detail) ? e.detail.join(", ") : e.detail}
                                  </span>
                                </div>
                              ))}
                            </div>
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  ))}
                </tbody>
              </table>
              {weakCount > 0 && (
                <div className="text-[11px] text-slate-400 p-3 bg-slate-50/50">
                  {weakCount} weak match{weakCount > 1 ? "es" : ""} hidden by default. Use &quot;Down to: Weak clue&quot; above to inspect.
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Parameter Clues */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        <ParamList title="Technical clues (wallets, GTM, payment hosts, contacts)" Icon={Fingerprint} params={params.filter((p) => p.group === "operator")} />
        <ParamList title="UI Similarity clues (APIs, code bundles, frameworks, UI)" Icon={Layers} params={params.filter((p) => p.group !== "operator")} />
      </div>
    </div>
  );
}

function StatCard({ Icon, title, value, sub }: { Icon: LucideIcon; title: string; value: string; sub: string }) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm min-w-0">
      <div className="flex items-center gap-2 text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
        <Icon className="w-4 h-4 text-slate-400" /> {title}
      </div>
      <div className="text-xl font-bold text-slate-900 mt-1 truncate">{value}</div>
      <div className="text-[11px] text-slate-500 mt-1 truncate">{sub}</div>
    </div>
  );
}

function TierBadge({ tier }: { tier: string }) {
  const t = TIERS[tier] || TIERS.none;
  return (
    <span className={`inline-block text-[11px] font-semibold px-2 py-0.5 rounded-full border ${t.cls}`}>
      {t.label}
    </span>
  );
}

function Score({ value, color }: { value: number; color: string }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <div className="w-20 h-1.5 bg-slate-100 rounded-full overflow-hidden">
        <div className={`h-full ${color}`} style={{ width: pct(value) }} />
      </div>
      <span className="w-10 font-semibold text-slate-800 tabular-nums">{pct(value)}</span>
    </div>
  );
}

function ParamList({ title, Icon, params }: { title: string; Icon: LucideIcon; params: Parameter[] }) {
  return (
    <div>
      <div className="section-header flex items-center gap-2 mb-2">
        <Icon className="w-4 h-4 text-slate-400" /> {title}
      </div>
      <div className="bg-white border border-slate-200 rounded-xl p-4 shadow-sm space-y-3">
        {params.length === 0 && <div className="text-sm text-slate-500">None found.</div>}
        {params.map((p) => (
          <div key={p.kind}>
            <div className="flex items-center gap-2 text-xs">
              <span className="font-mono font-semibold text-slate-800">{p.kind}</span>
              <span className="text-slate-400">
                {p.count} · weight {p.weight}
              </span>
            </div>
            <div className="flex flex-wrap gap-1 mt-1">
              {p.values.slice(0, 12).map((v) => (
                <span
                  key={v.value}
                  title={v.platform ? "from a multi-brand platform file" : v.value}
                  className={`text-[11px] font-mono px-1.5 py-0.5 rounded border max-w-[260px] truncate ${
                    v.platform
                      ? "bg-slate-50 text-slate-400 border-dashed border-slate-300"
                      : "bg-slate-50 text-slate-700 border-slate-200"
                  }`}
                >
                  {v.value}
                </span>
              ))}
              {p.count > 12 && <span className="text-[11px] text-slate-400 px-1">+{p.count - 12} more</span>}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
