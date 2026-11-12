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
  Check,
  Plus,
  Trash2,
  ArrowDown,
  ArrowRight,
  MoveUp,
  MoveDown,
  Save,
  FileText,
  SlidersHorizontal,
  ChevronDown,
  ChevronUp,
  Undo2,
  Wrench,
  Eye,
  CheckCircle,
  AlertTriangle
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface Section54Bullet {
  title: string;
  description: string;
}

interface WorkflowNode {
  text: string;
  bold?: boolean;
  terminal?: boolean;
  bullets?: string[];
}

interface Pillar {
  id: string;
  title: string;
  icon?: string;
  items?: string[];
  nodes: WorkflowNode[];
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
  root_nodes?: WorkflowNode[];
  pillars?: Pillar[] | any;
  pillars_dict?: any;
  section_5_4_bullets?: Section54Bullet[];
  is_customized?: boolean;
  compliance?: {
    ogai_section: string;
    annexure_code: string;
    requirement_name: string;
    legal_mandate: string;
    reassessment_mitigation: string;
  };
}

const QUICK_PRESETS = [
  { label: "+ Aviator Crash", targetType: "casino", text: "Aviator (Instant Crash Multiplier)", bold: true },
  { label: "+ JetX Multiplier", targetType: "casino", text: "JetX (Provably Fair Crash Game)", bold: false },
  { label: "+ Andar Bahar", targetType: "casino", text: "Andar Bahar Live Card Table", bold: false },
  { label: "+ Live Roulette", targetType: "casino", text: "European Roulette (Live Dealer)", bold: false },
  { label: "+ Teen Patti", targetType: "casino", text: "Teen Patti Rapid Live Bet", bold: false },
  { label: "+ In-Play Cricket", targetType: "sports", text: "Cricket Live Match Odds & Sessions", bold: true },
  { label: "+ Fancy Odds / Sessions", targetType: "sports", text: "Fancy Market (Over-by-Over Runs)", bold: false },
  { label: "+ Football Match Odds", targetType: "sports", text: "Football 1X2 & Goal Spreads", bold: false },
  { label: "+ Dynamic UPI QR", targetType: "cashier", text: "Merchant UPI ID & Dynamic QR Generated", bold: true },
  { label: "+ Intermediary Bank Mule", targetType: "cashier", text: "P2P Intermediary Bank Account Routed", bold: false },
  { label: "+ 12-Digit UTR Entry", targetType: "cashier", text: "Submit 12-Digit Banking UTR Number", bold: false },
  { label: "+ Instant Wallet Credit", targetType: "cashier", text: "Wallet Balance Updated (₹ Real-Money Available)", bold: true, terminal: true },
  { label: "+ WhatsApp Khaiwal", targetType: "satta", text: "WhatsApp Channel Direct Number Booking", bold: true },
  { label: "+ APK Direct Download", targetType: "apk", text: "Download Signed Android APK Package", bold: true },
  { label: "+ Video OCR Deal", targetType: "social", text: "Frame-by-Frame OCR & Deal Attribution", bold: true },
  { label: "+ Pinned Referral Link", targetType: "social", text: "Affiliate Tracking Link via Pinned Comments", bold: true },
  { label: "+ Telegram VIP Channel", targetType: "social", text: "Telegram Private Broadcaster / VIP Channel", bold: false },
  { label: "+ Promoter CPA Bounty", targetType: "cashier", text: "Promoter CPA Bounty / Commission Settlement", bold: true, terminal: true }
];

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
  const [isSaving, setIsSaving] = useState(false);
  const [isResetting, setIsResetting] = useState(false);
  const [copiedNarrative, setCopiedNarrative] = useState(false);
  const [zoom, setZoom] = useState(100);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [cacheKey, setCacheKey] = useState<number>(() => Date.now());
  const containerRef = useRef<HTMLDivElement>(null);

  // Studio Mode State
  const [viewMode, setViewMode] = useState<"studio" | "canvas">("studio");
  const [archetypeLabel, setArchetypeLabel] = useState<string>("");
  const [rootNodes, setRootNodes] = useState<WorkflowNode[]>([]);
  const [pillars, setPillars] = useState<Pillar[]>([]);
  const [section54Bullets, setSection54Bullets] = useState<Section54Bullet[]>([]);
  const [activePillarIdx, setActivePillarIdx] = useState<number>(0);
  const [expandedPillars, setExpandedPillars] = useState<Record<number, boolean>>({ 0: true, 1: true, 2: true });

  const syncStateFromData = (diagramData: WorkflowDiagramData) => {
    setData(diagramData);
    setArchetypeLabel(diagramData.archetype_label || "Online Casino & Sports Wagering Portal");

    if (Array.isArray(diagramData.root_nodes) && diagramData.root_nodes.length > 0) {
      setRootNodes(diagramData.root_nodes);
    } else {
      setRootNodes([
        { text: `Run URL -\n${diagramData.domain || "target"} to open Web App`, bold: true, terminal: true },
        { text: "User is on Home\nPage" },
        { text: "Tap on 'Log In /\nRegistration'" },
        { text: "Game launch home\nscreen (Lobby)", bold: true, terminal: true }
      ]);
    }

    if (Array.isArray(diagramData.pillars) && diagramData.pillars.length > 0) {
      const formattedPillars = diagramData.pillars.map((p: any, idx: number) => ({
        id: p.id || `pillar_${idx}`,
        title: p.title || `Pillar ${idx + 1}`,
        icon: p.icon || (idx === 0 ? "gamepad" : idx === 1 ? "trophy" : "creditcard"),
        items: p.items || [],
        nodes: Array.isArray(p.nodes) && p.nodes.length > 0
          ? p.nodes
          : (Array.isArray(p.items) ? p.items.map((it: string) => ({ text: it, bold: false })) : [])
      }));
      setPillars(formattedPillars);
    } else {
      setPillars([
        {
          id: "casino",
          title: "Pillar 1: Casino & Instant Games",
          icon: "gamepad",
          nodes: [
            { text: "Select Instant Game", bold: false },
            { text: "Aviator (Crash Multiplier)", bold: true },
            { text: "Live Roulette / Teen Patti", bold: false },
            { text: "Play Game\n(Real Money Wager)", bold: true, terminal: true }
          ]
        },
        {
          id: "sports",
          title: "Pillar 2: Sportsbook & Odds Wagering",
          icon: "trophy",
          nodes: [
            { text: "Select Category (Cricket / Football)", bold: true },
            { text: "Choose Match Odds / Session Market", bold: false },
            { text: "Odds Displayed & Stake Entered", bold: false },
            { text: "Bet Added to 'My Bets'", bold: true, terminal: true }
          ]
        },
        {
          id: "cashier",
          title: "Pillar 3: Cashier & Financial Rails",
          icon: "creditcard",
          nodes: [
            { text: "Tap Wallet & Deposit", bold: false },
            { text: "Dynamic UPI QR / P2P Bank", bold: true },
            { text: "Submit 12-Digit Banking UTR", bold: false },
            { text: "Wallet Balance Updated (Ready for Wagering)", bold: true, terminal: true }
          ]
        }
      ]);
    }

    if (Array.isArray(diagramData.section_5_4_bullets) && diagramData.section_5_4_bullets.length > 0) {
      setSection54Bullets(diagramData.section_5_4_bullets);
    } else {
      setSection54Bullets([
        {
          title: "Architecture & Infrastructure",
          description: `The investigated target ${diagramData.domain} functions as an active wagering platform deployed on cloud reverse-proxy infrastructure.`
        },
        {
          title: "User Interface & Game Types",
          description: "Provides responsive access to online casino instant crash titles and sportsbook wagering markets."
        },
        {
          title: "Payment & Cashier Gateway",
          description: "Utilizes dynamic Indian UPI QR codes and intermediary mule bank accounts requiring 12-digit UTR confirmation."
        },
        {
          title: "Core Engine & Settlement",
          description: "All stakes, live odds, and outcome settlements are managed centrally via the betting engine."
        }
      ]);
    }
  };

  const fetchDiagramData = async (force: boolean = false, reset: boolean = false) => {
    try {
      if (reset) setIsResetting(true);
      else if (force) setIsRegenerating(true);
      else setLoading(true);

      const params = new URLSearchParams();
      if (force) params.set("regenerate", "true");
      if (reset) params.set("reset", "true");

      const url = `/api/tasks/${activeTaskId}/workflow-diagram${params.toString() ? `?${params.toString()}` : ""}`;
      const res = await axios.get<WorkflowDiagramData>(url);
      syncStateFromData(res.data);
      setCacheKey(Date.now());

      if (reset) {
        toast.success("Reverted to automated crawler baseline components.");
      } else if (force) {
        toast.success("Workflow diagram re-analyzed matching official Section 5.4 format!");
      }
    } catch (err: any) {
      console.error("Failed to load workflow diagram:", err);
      toast.error("Workflow diagram temporarily unavailable");
    } finally {
      setLoading(false);
      setIsRegenerating(false);
      setIsResetting(false);
    }
  };

  useEffect(() => {
    fetchDiagramData(false);
  }, [activeTaskId]);

  const handleSaveCustomSpec = async () => {
    setIsSaving(true);
    try {
      const payload = {
        archetype_label: archetypeLabel,
        root_nodes: rootNodes,
        pillars: pillars,
        section_5_4_bullets: section54Bullets
      };
      const res = await axios.post(`/api/tasks/${activeTaskId}/workflow-diagram`, payload);
      syncStateFromData(res.data);
      setCacheKey(Date.now());
      toast.success("⚡ Workflow diagram compiled & synced directly into Section 5.4 court report!");
    } catch (err: any) {
      console.error("Save custom diagram failed:", err);
      toast.error("Failed to save & compile diagram: " + (err.response?.data?.detail || err.message));
    } finally {
      setIsSaving(false);
    }
  };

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
    if (!section54Bullets || section54Bullets.length === 0) return;
    const text = section54Bullets
      .map((b) => `* **${b.title}:** ${b.description}`)
      .join("\n\n");
    navigator.clipboard.writeText(text);
    setCopiedNarrative(true);
    toast.success("Section 5.4 Technical Architecture narrative copied to clipboard!");
    setTimeout(() => setCopiedNarrative(false), 2000);
  };

  // Node editing handlers
  const updateRootNode = (index: number, field: keyof WorkflowNode, value: any) => {
    setRootNodes((prev) => {
      const updated = [...prev];
      updated[index] = { ...updated[index], [field]: value };
      return updated;
    });
  };

  const addRootNode = () => {
    setRootNodes((prev) => [
      ...prev,
      { text: "New Journey Step", bold: false, terminal: false }
    ]);
  };

  const removeRootNode = (index: number) => {
    if (rootNodes.length <= 1) {
      toast.error("At least one initial access step is required.");
      return;
    }
    setRootNodes((prev) => prev.filter((_, i) => i !== index));
  };

  const moveRootNode = (index: number, direction: "up" | "down") => {
    const targetIdx = direction === "up" ? index - 1 : index + 1;
    if (targetIdx < 0 || targetIdx >= rootNodes.length) return;
    setRootNodes((prev) => {
      const updated = [...prev];
      const temp = updated[index];
      updated[index] = updated[targetIdx];
      updated[targetIdx] = temp;
      return updated;
    });
  };

  // Pillar editing handlers
  const updatePillarTitle = (pillarIdx: number, title: string) => {
    setPillars((prev) => {
      const updated = [...prev];
      updated[pillarIdx] = { ...updated[pillarIdx], title };
      return updated;
    });
  };

  const addPillar = () => {
    const newIdx = pillars.length + 1;
    setPillars((prev) => [
      ...prev,
      {
        id: `pillar_${Date.now()}`,
        title: `Pillar ${newIdx}: Custom Vertical`,
        icon: "gamepad",
        nodes: [
          { text: "Select Sub-Product", bold: false },
          { text: "Wager or Action Placed", bold: true, terminal: true }
        ]
      }
    ]);
    setExpandedPillars((prev) => ({ ...prev, [pillars.length]: true }));
    setActivePillarIdx(pillars.length);
  };

  const removePillar = (pillarIdx: number) => {
    if (pillars.length <= 1) {
      toast.error("At least one functional pillar is required for Section 5.4.");
      return;
    }
    setPillars((prev) => prev.filter((_, i) => i !== pillarIdx));
    if (activePillarIdx >= pillarIdx) {
      setActivePillarIdx(Math.max(0, activePillarIdx - 1));
    }
  };

  const updatePillarNode = (pillarIdx: number, nodeIdx: number, field: keyof WorkflowNode, value: any) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = [...updated[pillarIdx].nodes];
      currentNodes[nodeIdx] = { ...currentNodes[nodeIdx], [field]: value };
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const addPillarNode = (pillarIdx: number, presetText?: string, isBold: boolean = false, isTerminal: boolean = false) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = [...updated[pillarIdx].nodes];
      currentNodes.push({
        text: presetText || "New Operational Step",
        bold: isBold,
        terminal: isTerminal
      });
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const removePillarNode = (pillarIdx: number, nodeIdx: number) => {
    setPillars((prev) => {
      const updated = [...prev];
      const currentNodes = updated[pillarIdx].nodes.filter((_, i) => i !== nodeIdx);
      updated[pillarIdx] = { ...updated[pillarIdx], nodes: currentNodes };
      return updated;
    });
  };

  const movePillarNode = (pillarIdx: number, nodeIdx: number, direction: "up" | "down") => {
    const targetIdx = direction === "up" ? nodeIdx - 1 : nodeIdx + 1;
    const currentNodes = pillars[pillarIdx].nodes;
    if (targetIdx < 0 || targetIdx >= currentNodes.length) return;
    setPillars((prev) => {
      const updated = [...prev];
      const nodes = [...updated[pillarIdx].nodes];
      const temp = nodes[nodeIdx];
      nodes[nodeIdx] = nodes[targetIdx];
      nodes[targetIdx] = temp;
      updated[pillarIdx] = { ...updated[pillarIdx], nodes };
      return updated;
    });
  };

  // Quick preset chip click
  const handleQuickPresetClick = (preset: typeof QUICK_PRESETS[0]) => {
    // Determine best target pillar
    let targetIdx = activePillarIdx;
    if (preset.targetType === "casino") {
      const casinoIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("casino") || p.title.toLowerCase().includes("game"));
      if (casinoIdx !== -1) targetIdx = casinoIdx;
    } else if (preset.targetType === "sports") {
      const sportsIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("sports") || p.title.toLowerCase().includes("book"));
      if (sportsIdx !== -1) targetIdx = sportsIdx;
    } else if (preset.targetType === "cashier") {
      const cashIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("cash") || p.title.toLowerCase().includes("pay") || p.title.toLowerCase().includes("financial") || p.title.toLowerCase().includes("monetization"));
      if (cashIdx !== -1) targetIdx = cashIdx;
    } else if (preset.targetType === "social") {
      const socialIdx = pillars.findIndex((p) => p.title.toLowerCase().includes("video") || p.title.toLowerCase().includes("referral") || p.title.toLowerCase().includes("funnel") || p.title.toLowerCase().includes("telemetry"));
      if (socialIdx !== -1) targetIdx = socialIdx;
    }

    addPillarNode(targetIdx, preset.text, preset.bold, preset.terminal);
    setActivePillarIdx(targetIdx);
    setExpandedPillars((prev) => ({ ...prev, [targetIdx]: true }));
    toast.success(`Added "${preset.text}" to ${pillars[targetIdx]?.title || `Pillar ${targetIdx + 1}`}`);
  };

  // Narrative bullet updater
  const updateNarrativeBullet = (idx: number, field: "title" | "description", val: string) => {
    setSection54Bullets((prev) => {
      const updated = [...prev];
      updated[idx] = { ...updated[idx], [field]: val };
      return updated;
    });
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

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-1 py-4">
      {/* 1. Header Banner & Mode Controls */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs transition-all">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2.5 flex-wrap">
              <span className="p-2 bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-400 rounded-xl">
                <Workflow className="w-5 h-5" />
              </span>
              <h2 className="text-lg font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                Workflow Diagram & Technical Architecture Studio
              </h2>
              <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-900/60 dark:text-emerald-300 border border-emerald-300/60 dark:border-emerald-700/60">
                ANN-07 Evidentiary Standard
              </span>
              <span className="text-xs px-2.5 py-1 rounded-full font-medium bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                Section 5.4 Compliant
              </span>
              {data?.is_customized ? (
                <span className="text-xs px-2.5 py-1 rounded-full font-bold bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border border-amber-300/80 dark:border-amber-700/80 flex items-center gap-1">
                  <CheckCircle className="w-3 h-3 text-amber-600" /> Analyst Customized
                </span>
              ) : (
                <span className="text-xs px-2.5 py-1 rounded-full font-medium bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                  Automated Baseline
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500 dark:text-slate-400 leading-relaxed max-w-3xl">
              Official Technical Architecture & Navigational Workflow Builder for <strong className="text-slate-800 dark:text-slate-200">{data?.domain || "Target Site"}</strong>. Review crawler-captured components, add custom steps found during manual verification, and compile the 300-DPI court diagram and Draw.io XML with one click.
            </p>
          </div>

          {/* View Mode & Export Toolbar */}
          <div className="flex items-center gap-2 shrink-0 flex-wrap">
            <div className="bg-slate-100 dark:bg-slate-800/80 p-1 rounded-xl flex items-center border border-slate-200/80 dark:border-slate-700/80 mr-1">
              <button
                type="button"
                onClick={() => setViewMode("studio")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  viewMode === "studio"
                    ? "bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <Wrench className="w-3.5 h-3.5" />
                <span>Analyst Studio</span>
              </button>
              <button
                type="button"
                onClick={() => setViewMode("canvas")}
                className={`flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                  viewMode === "canvas"
                    ? "bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100"
                }`}
              >
                <Eye className="w-3.5 h-3.5" />
                <span>Canvas Preview</span>
              </button>
            </div>

            <Button
              variant="outline"
              size="sm"
              onClick={handleDownloadDrawio}
              disabled={loading}
              className="text-xs font-semibold gap-1.5 cursor-pointer rounded-xl border-emerald-300 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50"
              title="Download editable XML file to customize in draw.io / app.diagrams.net"
            >
              <FileCode className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Draw.io XML</span>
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
        <div className="mt-4 p-3.5 bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200/80 dark:border-emerald-900/50 rounded-xl flex items-start justify-between gap-3 flex-wrap">
          <div className="flex items-start gap-2.5 max-w-4xl">
            <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
            <div className="text-xs leading-relaxed text-emerald-900 dark:text-emerald-200">
              <span className="font-bold">Section 5.4 Architecture Verification: </span>
              Ensures all captured functional components (Casino, Sportsbook, Cashier Rails) accurately reflect the target website, with automatic synchronization into Section 5.4 of the generated report.
            </div>
          </div>
          {data?.is_customized && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => fetchDiagramData(false, true)}
              disabled={isResetting || loading}
              className="text-xs text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-950/40 gap-1.5 h-8 px-2.5 cursor-pointer"
              title="Discard analyst modifications and revert back to raw crawler extraction"
            >
              <Undo2 className={`w-3.5 h-3.5 ${isResetting ? "animate-spin" : ""}`} />
              <span>Reset to Defaults</span>
            </Button>
          )}
        </div>
      </div>

      {/* VIEW MODE 1: ANALYST STUDIO (COMPONENT EDITOR + LIVE SYNC PREVIEW) */}
      {viewMode === "studio" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* LEFT COLUMN: COMPONENT EDITOR (7 COLS) */}
          <div className="lg:col-span-7 space-y-6">
            {/* Quick Component Preset Chips */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs space-y-2.5">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                  <Sparkles className="w-3.5 h-3.5 text-amber-500" />
                  1-Click Quick Add Common Components
                </span>
                <span className="text-[11px] text-slate-400">
                  Targeting: <strong className="text-emerald-600">{pillars[activePillarIdx]?.title || "Active Pillar"}</strong>
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {QUICK_PRESETS.map((preset, pIdx) => (
                  <button
                    key={pIdx}
                    type="button"
                    onClick={() => handleQuickPresetClick(preset)}
                    className="text-[11px] px-2.5 py-1 rounded-lg font-medium bg-slate-50 dark:bg-slate-800 text-slate-700 dark:text-slate-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/60 hover:text-emerald-700 dark:hover:text-emerald-300 border border-slate-200 dark:border-slate-700 transition-all cursor-pointer flex items-center gap-1"
                  >
                    <span>{preset.label}</span>
                  </button>
                ))}
              </div>
            </div>

            {/* Archetype Label & Site Classification */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-2">
                  <Layers className="w-4 h-4 text-emerald-500" />
                  Platform Architecture Archetype
                </h3>
                <span className="text-[11px] text-slate-400">Displayed in diagram title header</span>
              </div>
              <div className="flex gap-2">
                <Input
                  value={archetypeLabel}
                  onChange={(e) => setArchetypeLabel(e.target.value)}
                  placeholder="e.g. Online Casino & Sports Wagering Portal, Satta Matka Engine, Betting Exchange"
                  className="text-xs h-9 font-semibold text-slate-800 dark:text-slate-100"
                />
              </div>
            </div>

            {/* Top Sequential Root Steps */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    Stage 1: Initial Entry & Authentication Flow
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Sequential root nodes leading to the main game lobby and vertical branching point
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={addRootNode}
                  className="text-xs h-8 gap-1.5 border-emerald-300 text-emerald-700 dark:border-emerald-800 dark:text-emerald-300 hover:bg-emerald-50 dark:hover:bg-emerald-950/50 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Step</span>
                </Button>
              </div>

              <div className="space-y-2.5">
                {rootNodes.map((node, idx) => (
                  <div
                    key={idx}
                    className="p-3 bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 rounded-xl flex items-start gap-3 transition-all"
                  >
                    <div className="flex flex-col items-center justify-center gap-1 pt-1">
                      <span className="text-[11px] font-mono font-bold px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300 min-w-6 text-center">
                        #{idx + 1}
                      </span>
                      <div className="flex flex-col gap-0.5">
                        <button
                          type="button"
                          onClick={() => moveRootNode(idx, "up")}
                          disabled={idx === 0}
                          className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                          title="Move up"
                        >
                          <MoveUp className="w-3 h-3" />
                        </button>
                        <button
                          type="button"
                          onClick={() => moveRootNode(idx, "down")}
                          disabled={idx === rootNodes.length - 1}
                          className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                          title="Move down"
                        >
                          <MoveDown className="w-3 h-3" />
                        </button>
                      </div>
                    </div>

                    <div className="flex-1 space-y-2">
                      <textarea
                        value={node.text}
                        onChange={(e) => updateRootNode(idx, "text", e.target.value)}
                        rows={2}
                        className="w-full text-xs font-medium p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-emerald-500"
                        placeholder="Node text (use newline for line break)"
                      />
                      <div className="flex items-center gap-4 text-[11px] text-slate-500">
                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={!!node.bold}
                            onChange={(e) => updateRootNode(idx, "bold", e.target.checked)}
                            className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                          />
                          <span>Bold Highlight</span>
                        </label>
                        <label className="flex items-center gap-1.5 cursor-pointer">
                          <input
                            type="checkbox"
                            checked={!!node.terminal}
                            onChange={(e) => updateRootNode(idx, "terminal", e.target.checked)}
                            className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                          />
                          <span>Key Milestone / Lobby Launch</span>
                        </label>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => removeRootNode(idx)}
                      className="p-1 text-slate-400 hover:text-rose-500 rounded-lg cursor-pointer transition-all"
                      title="Delete step"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {/* Functional Pillars / Operational Verticals */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <span className="w-2 h-2 rounded-full bg-blue-500" />
                    Stage 2: Wagering Verticals & Operational Pillars
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Parallel vertical pillars (Casino, Sportsbook, Cashier Rails) rendered below the main lobby
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={addPillar}
                  className="text-xs h-8 gap-1.5 border-blue-300 text-blue-700 dark:border-blue-800 dark:text-blue-300 hover:bg-blue-50 dark:hover:bg-blue-950/50 cursor-pointer"
                >
                  <Plus className="w-3.5 h-3.5" />
                  <span>Add Pillar</span>
                </Button>
              </div>

              {/* Pillars List */}
              <div className="space-y-4">
                {pillars.map((pillar, pIdx) => {
                  const isExpanded = !!expandedPillars[pIdx];
                  const isActive = activePillarIdx === pIdx;
                  const borderClass = isActive
                    ? "border-emerald-400 dark:border-emerald-600 ring-2 ring-emerald-500/10"
                    : "border-slate-200 dark:border-slate-800";

                  return (
                    <div
                      key={pillar.id || pIdx}
                      onClick={() => setActivePillarIdx(pIdx)}
                      className={`bg-slate-50/70 dark:bg-slate-800/40 border ${borderClass} rounded-2xl p-4 transition-all`}
                    >
                      <div className="flex items-center justify-between gap-3">
                        <div className="flex items-center gap-2 flex-1">
                          <span className="p-1.5 rounded-lg bg-emerald-100 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300 font-mono text-xs font-bold">
                            P{pIdx + 1}
                          </span>
                          <Input
                            value={pillar.title}
                            onChange={(e) => updatePillarTitle(pIdx, e.target.value)}
                            className="text-xs font-bold h-8 flex-1 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700"
                            placeholder="Pillar Title (e.g. Pillar 1: Casino & Instant Games)"
                          />
                          <span className="text-[11px] text-slate-400 shrink-0">
                            ({pillar.nodes?.length || 0} steps)
                          </span>
                        </div>

                        <div className="flex items-center gap-1.5 shrink-0">
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              setExpandedPillars((prev) => ({ ...prev, [pIdx]: !prev[pIdx] }));
                            }}
                            className="p-1.5 rounded-lg text-slate-500 hover:bg-slate-200 dark:hover:bg-slate-700 cursor-pointer"
                            title={isExpanded ? "Collapse" : "Expand"}
                          >
                            {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                          </button>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              removePillar(pIdx);
                            }}
                            className="p-1.5 rounded-lg text-slate-400 hover:text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/40 cursor-pointer"
                            title="Remove Pillar"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </div>

                      {/* Expanded Node Steps */}
                      {isExpanded && (
                        <div className="mt-3.5 space-y-2 border-t border-slate-200/80 dark:border-slate-700/80 pt-3">
                          {pillar.nodes.map((node, nIdx) => (
                            <div
                              key={nIdx}
                              className="p-2.5 bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-700/90 rounded-xl flex items-start gap-2.5 shadow-2xs"
                            >
                              <div className="flex flex-col items-center justify-center gap-0.5 pt-0.5">
                                <span className="text-[10px] font-mono text-slate-400">
                                  #{nIdx + 1}
                                </span>
                                <div className="flex flex-col gap-0.5">
                                  <button
                                    type="button"
                                    onClick={() => movePillarNode(pIdx, nIdx, "up")}
                                    disabled={nIdx === 0}
                                    className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                                  >
                                    <MoveUp className="w-2.5 h-2.5" />
                                  </button>
                                  <button
                                    type="button"
                                    onClick={() => movePillarNode(pIdx, nIdx, "down")}
                                    disabled={nIdx === pillar.nodes.length - 1}
                                    className="p-0.5 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 disabled:opacity-30 cursor-pointer"
                                  >
                                    <MoveDown className="w-2.5 h-2.5" />
                                  </button>
                                </div>
                              </div>

                              <div className="flex-1 space-y-1.5">
                                <textarea
                                  value={node.text}
                                  onChange={(e) => updatePillarNode(pIdx, nIdx, "text", e.target.value)}
                                  rows={node.text.includes("\n") ? 2 : 1}
                                  className="w-full text-xs font-medium p-1.5 rounded-lg bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-emerald-500"
                                  placeholder="Component step text"
                                />
                                <div className="flex items-center gap-3 text-[10px] text-slate-500">
                                  <label className="flex items-center gap-1 cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={!!node.bold}
                                      onChange={(e) => updatePillarNode(pIdx, nIdx, "bold", e.target.checked)}
                                      className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                                    />
                                    <span>Bold Title</span>
                                  </label>
                                  <label className="flex items-center gap-1 cursor-pointer">
                                    <input
                                      type="checkbox"
                                      checked={!!node.terminal}
                                      onChange={(e) => updatePillarNode(pIdx, nIdx, "terminal", e.target.checked)}
                                      className="rounded border-slate-300 text-emerald-600 focus:ring-emerald-500"
                                    />
                                    <span>Outcome / Terminal Node</span>
                                  </label>
                                </div>
                              </div>

                              <button
                                type="button"
                                onClick={() => removePillarNode(pIdx, nIdx)}
                                className="p-1 text-slate-400 hover:text-rose-500 cursor-pointer"
                                title="Delete node"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          ))}

                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => addPillarNode(pIdx)}
                            className="w-full text-xs h-7 gap-1 border border-dashed border-slate-300 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer"
                          >
                            <Plus className="w-3 h-3" />
                            <span>Add Node to {pillar.title}</span>
                          </Button>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Section 5.4 Report Narrative Customizer */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
              <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                    <FileText className="w-4 h-4 text-purple-500" />
                    Section 5.4 Report Narrative (Court Document Synced)
                  </h3>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Mandatory 4-pillar narrative attached in official Word & PDF reports directly above the workflow flowchart
                  </p>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={handleCopyNarrative}
                  className="text-xs h-8 gap-1.5 cursor-pointer"
                >
                  {copiedNarrative ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                  <span>{copiedNarrative ? "Copied" : "Copy"}</span>
                </Button>
              </div>

              <div className="grid grid-cols-1 gap-3">
                {section54Bullets.map((bullet, bIdx) => (
                  <div
                    key={bIdx}
                    className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700/80 space-y-1.5"
                  >
                    <div className="flex items-center gap-2">
                      <span className="w-1.5 h-1.5 rounded-full bg-purple-500 shrink-0" />
                      <Input
                        value={bullet.title}
                        onChange={(e) => updateNarrativeBullet(bIdx, "title", e.target.value)}
                        className="text-xs font-bold h-7 bg-white dark:bg-slate-900 border-slate-200 dark:border-slate-700"
                        placeholder="Bullet Title"
                      />
                    </div>
                    <textarea
                      value={bullet.description}
                      onChange={(e) => updateNarrativeBullet(bIdx, "description", e.target.value)}
                      rows={2}
                      className="w-full text-xs font-normal p-2 rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 text-slate-800 dark:text-slate-200 focus:outline-purple-500 leading-relaxed"
                      placeholder="Official narrative description..."
                    />
                  </div>
                ))}
              </div>
            </div>

            {/* Primary Action Button (Bottom Sticky Bar) */}
            <div className="sticky bottom-4 z-20 bg-slate-900/95 dark:bg-slate-950/95 backdrop-blur-md p-3.5 rounded-2xl border border-slate-800 shadow-xl flex items-center justify-between gap-4">
              <div className="flex items-center gap-2 text-xs text-slate-300">
                <span className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
                <span>Edits ready to compile into 300 DPI high-definition canvas</span>
              </div>
              <Button
                variant="default"
                size="default"
                onClick={handleSaveCustomSpec}
                disabled={isSaving || loading}
                className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs gap-2 px-5 py-2.5 rounded-xl shadow-lg cursor-pointer"
              >
                {isSaving ? (
                  <>
                    <RefreshCw className="w-4 h-4 animate-spin" />
                    <span>Compiling 300 DPI Canvas...</span>
                  </>
                ) : (
                  <>
                    <Save className="w-4 h-4" />
                    <span>Generate & Apply to Court Report</span>
                  </>
                )}
              </Button>
            </div>
          </div>

          {/* RIGHT COLUMN: STICKY LIVE CANVAS PREVIEW (5 COLS) */}
          <div className="lg:col-span-5 space-y-4 lg:sticky lg:top-4 self-start">
            <div className="bg-slate-900 rounded-2xl border border-slate-800 shadow-md overflow-hidden">
              <div className="bg-slate-900/90 backdrop-blur-md border-b border-slate-800 px-4 py-2.5 flex items-center justify-between text-slate-200">
                <div className="flex items-center gap-2 text-xs font-semibold">
                  <span className="w-2 h-2 rounded-full bg-emerald-400" />
                  <span>Live Architecture Preview</span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={handleZoomOut}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Zoom Out"
                  >
                    <ZoomOut className="w-3.5 h-3.5" />
                  </button>
                  <span className="text-[11px] font-mono font-medium px-1.5 py-0.5 rounded bg-slate-800 text-slate-300">
                    {zoom}%
                  </span>
                  <button
                    onClick={handleZoomIn}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Zoom In"
                  >
                    <ZoomIn className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={handleResetZoom}
                    className="p-1 hover:bg-slate-800 rounded text-slate-400 hover:text-white transition-all cursor-pointer"
                    title="Reset Zoom"
                  >
                    <RotateCcw className="w-3 h-3" />
                  </button>
                </div>
              </div>

              <div className="p-4 bg-slate-950/70 overflow-auto flex items-center justify-center min-h-[480px]">
                {loading || isSaving ? (
                  <div className="flex flex-col items-center justify-center gap-2.5 py-20 text-slate-400">
                    <RefreshCw className="w-7 h-7 animate-spin text-emerald-500" />
                    <p className="text-xs font-medium">
                      {isSaving ? "Compiling 300-DPI high-res diagram..." : "Loading architecture..."}
                    </p>
                  </div>
                ) : data?.diagram_url ? (
                  <div
                    className="transition-all duration-150 ease-out flex justify-center"
                    style={{ width: `${zoom}%`, maxWidth: "none" }}
                  >
                    <img
                      src={`${data.diagram_url}?_cb=${cacheKey}`}
                      alt={`Workflow diagram for ${data.domain}`}
                      className="rounded-lg shadow-xl border border-slate-200/20 max-w-full h-auto bg-white"
                    />
                  </div>
                ) : (
                  <div className="text-center py-16 text-slate-400 space-y-2">
                    <Info className="w-7 h-7 mx-auto text-slate-500" />
                    <p className="text-xs">Diagram not compiled yet.</p>
                  </div>
                )}
              </div>

              {/* Status footer */}
              <div className="px-4 py-2.5 bg-slate-950 border-t border-slate-800/80 flex items-center justify-between text-[11px] text-slate-400">
                <span className="flex items-center gap-1.5 text-emerald-400 font-medium">
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Court Report Sync Active
                </span>
                <span>{data?.file_size_kb || 0} KB • 300 DPI</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* VIEW MODE 2: EXPANSIVE FULL CANVAS PREVIEW */}
      {viewMode === "canvas" && (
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
          <div className="p-6 overflow-auto flex items-center justify-center min-h-[650px] bg-slate-950/60">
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
      )}
    </div>
  );
}
