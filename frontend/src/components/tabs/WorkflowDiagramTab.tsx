"use client";

import { useEffect, useState, useRef } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  Workflow,
  Download,
  RotateCcw,
  ZoomIn,
  ZoomOut,
  Maximize2,
  Minimize2,
  ShieldCheck,
  CheckCircle2,
  Sparkles,
  Gamepad2,
  Trophy,
  CreditCard,
  RefreshCw,
  ExternalLink,
  Layers,
  Info,
  FileCode,
  Copy,
  Check
} from "lucide-react";
import { Button } from "@/components/ui/button";

interface Section54Bullet {
  title: string;
  description: string;
}

interface WorkflowDiagramData {
  status: string;
  task_id: number | string;
  domain: string;
  url: string;
  diagram_url: string;
  diagram_filename: string;
  file_size_kb: number;
  resolution: string;
  archetype?: string;
  archetype_label?: string;
  pillars: any;
  section_5_4_bullets?: Section54Bullet[];
  compliance: {
    ogai_section: string;
    annexure_code: string;
    requirement_name: string;
    legal_mandate: string;
    reassessment_mitigation: string;
  };
}

export function WorkflowDiagramTab({
  taskId,
  summaryData,
}: {
  taskId: string | null;
  summaryData?: any;
}) {
  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || "172";
  const [data, setData] = useState<WorkflowDiagramData | null>(null);
  const [loading, setLoading] = useState(true);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [copiedNarrative, setCopiedNarrative] = useState(false);
  const [zoom, setZoom] = useState(100);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [cacheKey, setCacheKey] = useState<number>(() => Date.now());
  const containerRef = useRef<HTMLDivElement>(null);

  const fetchDiagramData = async (force: boolean = false) => {
    try {
      if (force) setIsRegenerating(true);
      else setLoading(true);

      const url = `/api/tasks/${activeTaskId}/workflow-diagram${force ? "?regenerate=true" : ""}`;
      const res = await axios.get<WorkflowDiagramData>(url);
      setData(res.data);
      if (force) {
        setCacheKey(Date.now());
        toast.success("Workflow diagram regenerated matching official Section 5.4 format!");
      }
    } catch (err: any) {
      console.error("Failed to load workflow diagram:", err);
      toast.error("Workflow diagram temporarily unavailable");
    } finally {
      setLoading(false);
      setIsRegenerating(false);
    }
  };

  useEffect(() => {
    fetchDiagramData(false);
  }, [activeTaskId]);

  const handleDownload = () => {
    if (!data?.diagram_url) return;
    const link = document.createElement("a");
    link.href = `${data.diagram_url}?_cb=${cacheKey}`;
    link.download = `${data.domain || `task_${activeTaskId}`}_workflow_diagram_ANN07.png`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    toast.success("Downloading 300 DPI high-resolution architecture diagram");
  };

  const handleDownloadDrawio = () => {
    const drawioUrl = `/outputs/${activeTaskId}/workflow_diagram.drawio`;
    const link = document.createElement("a");
    link.href = `${drawioUrl}?_cb=${cacheKey}`;
    link.download = `${data?.domain || `task_${activeTaskId}`}_architecture.drawio`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    toast.success("Downloading editable draw.io XML file (open in app.diagrams.net)");
  };

  const handleCopyNarrative = () => {
    if (!data?.section_5_4_bullets || data.section_5_4_bullets.length === 0) return;
    const text = data.section_5_4_bullets
      .map((b) => `* **${b.title}:** ${b.description}`)
      .join("\n\n");
    navigator.clipboard.writeText(text);
    setCopiedNarrative(true);
    toast.success("Section 5.4 Technical Architecture narrative copied to clipboard!");
    setTimeout(() => setCopiedNarrative(false), 2000);
  };

  const handleResetZoom = () => setZoom(100);
  const handleZoomIn = () => setZoom((prev) => Math.min(prev + 20, 200));
  const handleZoomOut = () => setZoom((prev) => Math.max(prev - 20, 60));

  const toggleFullscreen = () => {
    if (!containerRef.current) return;
    if (!isFullscreen) {
      if (containerRef.current.requestFullscreen) {
        containerRef.current.requestFullscreen();
      }
      setIsFullscreen(true);
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen();
      }
      setIsFullscreen(false);
    }
  };

  // Normalize pillars array for adaptive UI rendering
  const normalizedPillars: Array<{
    id: string;
    title: string;
    icon?: string;
    items: string[];
  }> = Array.isArray(data?.pillars)
    ? data.pillars
    : [
        {
          id: "casino",
          title: "Pillar 1: Casino & Instant Games",
          icon: "gamepad",
          items: (data?.pillars as any)?.casino_games || ["Aviator", "JetX", "Roulette"],
        },
        {
          id: "sports",
          title: "Pillar 2: Sportsbook & Odds Wagering",
          icon: "trophy",
          items: (data?.pillars as any)?.sports_betting || ["Cricket", "Football", "Tennis"],
        },
        {
          id: "cashier",
          title: "Pillar 3: Cashier & Financial Rails",
          icon: "creditcard",
          items: (data?.pillars as any)?.payment_cashier || ["UPI", "Bank Transfer", "QR Code"],
        },
      ];

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-1 py-4">
      {/* 1. Header Banner & Actions */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs transition-all">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="p-2 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 rounded-xl">
                <Workflow className="w-5 h-5" />
              </span>
              <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                Technical Architecture & User Journey Flowchart
              </h2>
              <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-300 border border-emerald-300/60 dark:border-emerald-700/60">
                ANN-07 Evidentiary Standard
              </span>
              <span className="text-xs px-2.5 py-1 rounded-full font-medium bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Section 5.4 Compliant
              </span>
              {data?.archetype_label ? (
                <span className="text-xs px-2.5 py-1 rounded-full font-semibold bg-purple-50 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                  {data.archetype_label}
                </span>
              ) : null}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed max-w-3xl">
              {data?.archetype_label ? (
                <span>
                  Evidentiary architecture flowchart dynamically profiled for <strong className="text-slate-800 dark:text-slate-200">{data.domain}</strong> ({data.archetype_label}), mapping discovered navigation routes, wagering verticals, and cashier settlement rails.
                </span>
              ) : (
                "Official navigational flowchart illustrating target URL initiation, player authentication, wagering verticals, and cashier rail."
              )}
            </p>
          </div>

          <div className="flex items-center gap-2 shrink-0 flex-wrap">
            <Button
              variant="outline"
              size="sm"
              onClick={() => fetchDiagramData(true)}
              disabled={isRegenerating || loading}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl border-slate-300 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isRegenerating ? "animate-spin text-emerald-600" : ""}`} />
              <span>{isRegenerating ? "Regenerating..." : "Regenerate"}</span>
            </Button>

            <Button
              variant="outline"
              size="sm"
              onClick={handleDownloadDrawio}
              disabled={loading}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl border-emerald-300 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50"
              title="Download editable XML file to customize in draw.io / app.diagrams.net"
            >
              <FileCode className="w-3.5 h-3.5" />
              <span>Edit in Draw.io</span>
            </Button>

            <Button
              variant="default"
              size="sm"
              onClick={handleDownload}
              disabled={loading || !data?.diagram_url}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl bg-emerald-600 hover:bg-emerald-700 text-white shadow-xs"
            >
              <Download className="w-3.5 h-3.5" />
              <span>Download 300 DPI</span>
            </Button>
          </div>
        </div>

        {/* 2. Reassessment & Compliance Context Card */}
        <div className="mt-4 p-3.5 bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200/80 dark:border-emerald-900/50 rounded-xl flex items-start gap-3">
          <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
          <div className="text-xs leading-relaxed text-emerald-900 dark:text-emerald-200">
            <span className="font-bold">OGAI / MeitY Quality Assurance: </span>
            This automated diagram satisfies Section 5.4 of the Technical Assessment Guidelines. In the 7th OGAI cycle, 56 out of 125 manual submissions were sent back for reassessment due to missing workflow diagrams. Our automated generator produces authentic architecture flowcharts directly from crawler telemetry and OCR evidence for every target—dynamically tailoring verticals (Betting Exchange, Satta Matka, or Mobile Gaming) to each site.
          </div>
        </div>
      </div>

      {/* 3. Discovered Functional Architecture Pillars */}
      <div className={`grid grid-cols-1 ${normalizedPillars.length === 2 ? 'md:grid-cols-2' : normalizedPillars.length === 4 ? 'md:grid-cols-4' : 'md:grid-cols-3'} gap-4`}>
        {normalizedPillars.map((p, idx) => {
          const iconColor = idx === 0 ? "bg-amber-100 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400" :
                            idx === 1 ? (normalizedPillars.length === 2 ? "bg-emerald-100 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400" : "bg-sky-100 text-sky-600 dark:bg-sky-950/60 dark:text-sky-400") :
                            "bg-emerald-100 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400";
          return (
            <div key={p.id || idx} className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs space-y-2">
              <div className="flex items-center gap-2 text-slate-800 dark:text-slate-100 font-bold text-xs">
                <span className={`p-1.5 rounded-lg ${iconColor}`}>
                  {p.icon === "dice" ? <Sparkles className="w-4 h-4" /> :
                   p.icon === "trophy" ? <Trophy className="w-4 h-4" /> :
                   p.icon === "creditcard" ? <CreditCard className="w-4 h-4" /> :
                   <Gamepad2 className="w-4 h-4" />}
                </span>
                <span>{p.title}</span>
              </div>
              <div className="flex flex-wrap gap-1.5 pt-1">
                {(p.items || []).map((item, i) => (
                  <span
                    key={i}
                    className="text-[11px] px-2 py-0.5 rounded-md font-medium bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200/60 dark:border-slate-700/60"
                  >
                    {item}
                  </span>
                ))}
              </div>
            </div>
          );
        })}
      </div>

      {/* 4. Section 5.4 Technical Architecture & Operational Assessment Narrative */}
      {data?.section_5_4_bullets && data.section_5_4_bullets.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-3">
          <div className="flex items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <span className="p-1.5 rounded-lg bg-blue-100 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
                <FileCode className="w-4 h-4" />
              </span>
              <div>
                <h4 className="text-sm font-bold text-slate-800 dark:text-slate-100">
                  Section 5.4 Technical Architecture & Operational Assessment
                </h4>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  Mandatory descriptive analysis attached above the workflow architecture diagram
                </p>
              </div>
            </div>
            <Button
              size="sm"
              variant="outline"
              onClick={handleCopyNarrative}
              className="text-xs h-8 gap-1.5 border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800 cursor-pointer"
            >
              {copiedNarrative ? (
                <>
                  <Check className="w-3.5 h-3.5 text-emerald-500" />
                  <span className="text-emerald-600 dark:text-emerald-400 font-medium">Copied</span>
                </>
              ) : (
                <>
                  <Copy className="w-3.5 h-3.5 text-slate-500" />
                  <span>Copy Narrative for Report</span>
                </>
              )}
            </Button>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
            {data.section_5_4_bullets.map((bullet, idx) => (
              <div
                key={idx}
                className="p-3 rounded-xl bg-slate-50/80 dark:bg-slate-800/40 border border-slate-200/60 dark:border-slate-700/60 space-y-1"
              >
                <div className="flex items-center gap-2">
                  <span className="w-1.5 h-1.5 rounded-full bg-blue-500 shrink-0" />
                  <span className="text-xs font-bold text-slate-800 dark:text-slate-200">
                    {bullet.title}
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed pl-3.5">
                  {bullet.description}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 5. Interactive Diagram Viewer Canvas */}
      <div
        ref={containerRef}
        className="bg-slate-900 rounded-2xl border border-slate-800 shadow-md overflow-hidden relative"
      >
        {/* Floating Toolbar */}
        <div className="sticky top-0 z-10 bg-slate-900/90 backdrop-blur-md border-b border-slate-800/80 px-4 py-2.5 flex items-center justify-between gap-3 text-slate-200">
          <div className="flex items-center gap-2 text-xs font-medium">
            <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
            <span className="font-bold text-white tracking-wide">
              {data?.domain || "Target Platform"}
            </span>
            <span className="text-slate-500">•</span>
            <span className="text-slate-400">
              {data?.resolution || "300 DPI High-Resolution"}
            </span>
            {data?.file_size_kb ? (
              <>
                <span className="text-slate-500">•</span>
                <span className="text-slate-400">{data.file_size_kb} KB</span>
              </>
            ) : null}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={handleZoomOut}
              className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
              title="Zoom Out"
            >
              <ZoomOut className="w-4 h-4" />
            </button>
            <span className="text-xs font-mono font-medium px-2 py-0.5 rounded bg-slate-800/80 text-slate-300 min-w-12 text-center">
              {zoom}%
            </span>
            <button
              onClick={handleZoomIn}
              className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
              title="Zoom In"
            >
              <ZoomIn className="w-4 h-4" />
            </button>
            <button
              onClick={handleResetZoom}
              className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
              title="Reset Zoom"
            >
              <RotateCcw className="w-3.5 h-3.5" />
            </button>
            <div className="h-4 w-px bg-slate-800 mx-1" />
            <button
              onClick={toggleFullscreen}
              className="p-1.5 hover:bg-slate-800 rounded-lg text-slate-400 hover:text-white transition-all cursor-pointer"
              title={isFullscreen ? "Exit Fullscreen" : "Fullscreen Preview"}
            >
              {isFullscreen ? <Minimize2 className="w-4 h-4" /> : <Maximize2 className="w-4 h-4" />}
            </button>
          </div>
        </div>

        {/* Canvas Display */}
        <div className="p-6 overflow-auto flex items-center justify-center min-h-[600px] bg-slate-950/60">
          {loading ? (
            <div className="flex flex-col items-center justify-center gap-3 py-20 text-slate-400">
              <RefreshCw className="w-7 h-7 animate-spin text-emerald-500" />
              <p className="text-xs font-medium">Generating Section 5.4 architecture flowchart...</p>
            </div>
          ) : data?.diagram_url ? (
            <div
              className="transition-all duration-150 ease-out flex justify-center"
              style={{ width: `${zoom}%`, maxWidth: "none" }}
            >
              <img
                src={`${data.diagram_url}?_cb=${cacheKey}`}
                alt={`Technical Architecture and User Journey Workflow Diagram for ${data.domain}`}
                className="rounded-xl shadow-2xl border border-slate-200/20 max-w-full h-auto bg-white"
              />
            </div>
          ) : (
            <div className="text-center py-20 text-slate-400 space-y-2">
              <Info className="w-8 h-8 mx-auto text-slate-500" />
              <p className="text-xs">Diagram not available for this task.</p>
              <Button
                size="sm"
                variant="outline"
                onClick={() => fetchDiagramData(true)}
                className="text-xs font-semibold cursor-pointer"
              >
                Generate Diagram Now
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
