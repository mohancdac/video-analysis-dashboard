"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import axios from "axios";
import {
  Loader2,
  CheckCircle2,
  Clock,
  ShieldCheck,
  AlertTriangle,
  Copy,
  Check,
  Bell,
  BellOff,
  Maximize2,
  X,
  Search,
  Terminal,
  ExternalLink,
  QrCode,
  CreditCard,
  Globe,
  Radio,
  FileCheck2,
  ChevronDown,
  ChevronUp,
  ChevronLeft,
  ChevronRight,
  Play,
  Pause,
  RotateCcw,
  History,
  Square,
  Sparkles,
  Smartphone,
  User
} from "lucide-react";
import { toast } from "sonner";
import { formatDurationMinSec } from "@/lib/utils";

interface ActiveInvestigationHUDProps {
  taskId: string;
  taskData: any;
  onStop: () => void;
  isStopping: boolean;
}

const MILESTONE_STAGES = [
  {
    id: 0,
    shortName: "Website Access",
    title: "01. Website & Server Access",
    desc: "Connects to target website, resolves hosting server IP, geo-location, and verifies live SSL security certificate.",
    subtasks: [
      "Website URL validation & canonical domain check",
      "Hosting server IP address & country location lookup",
      "Live SSL/TLS encryption certificate verification"
    ]
  },
  {
    id: 1,
    shortName: "Login & Navigation",
    title: "02. Login & Screen Navigation",
    desc: "Bypasses anti-bot popups, signs in with seed account, and navigates live betting lobbies and game sections.",
    subtasks: [
      "Automatic popup, cookie banner & age gate dismissal",
      "Automated test account login & session verification",
      "Browsing sportsbook decimal odds & live casino lobbies"
    ]
  },
  {
    id: 2,
    shortName: "Payment Detection",
    title: "03. Payment & Account Detection",
    desc: "Opens deposit cashier, intercepts payment gateway APIs, and captures dynamic UPI QR codes and bank accounts.",
    subtasks: [
      "Cashier & recharge button triggering",
      "Payment gateway REST API request interception",
      "Dynamic UPI QR code scanning & VPA account capture"
    ]
  },
  {
    id: 3,
    shortName: "Video Recording",
    title: "04. Screen Recording & Video OCR",
    desc: "Records tamper-proof 1080p full-screen video with SHA-256 hash seal and extracts keyframes at 1 FPS.",
    subtasks: [
      "Continuous 1080p HD video recording of full session",
      "Cryptographic SHA-256 tamper-proof video hash",
      "Frame-by-frame extraction (1 FPS) for computer vision OCR"
    ]
  },
  {
    id: 4,
    shortName: "Keyword Extraction",
    title: "05. Keyword & Odds Extraction",
    desc: "Reads on-screen text via OCR, identifying gambling keywords, betting multipliers, and live match odds.",
    subtasks: [
      "Optical Character Recognition (OCR) on video frames",
      "Gambling keyword classification (Casino, Aviator, Teen Patti)",
      "Betting odds & multiplier value detection"
    ]
  },
  {
    id: 5,
    shortName: "Similarity Check",
    title: "06. Website Similarity Check",
    desc: "Generates visual and textual embeddings to compare website against known illegal betting mirror fleets.",
    subtasks: [
      "Visual screenshot embedding and vector matching",
      "Comparison against cataloged illegal betting networks",
      "Mirror fleet & clone platform attribution scoring"
    ]
  },
  {
    id: 6,
    shortName: "Evidence Summary",
    title: "07. Observation & Evidence Summary",
    desc: "AI forensic analysis synthesizes key captured frames, payment telemetry, and technical observations.",
    subtasks: [
      "AI synthesis of investigation session observations",
      "Consolidation of intercepted deposit accounts & VPAs",
      "Legal violation finding & evidence timeline compilation"
    ]
  },
  {
    id: 7,
    shortName: "Report Generation",
    title: "08. Final Report Generation",
    desc: "Compiles standardized court-ready Word DOCX and 300-DPI PDF reports with Section 65B electronic evidence certificates.",
    subtasks: [
      "Executive summary & forensic finding compilation",
      "Section 65B Indian Evidence Act certificate generation",
      "Automated Word DOCX & high-DPI PDF report synthesis"
    ]
  }
];

export function ActiveInvestigationHUD({
  taskId,
  taskData,
  onStop,
  isStopping
}: ActiveInvestigationHUDProps) {
  const [selectedMilestone, setSelectedMilestone] = useState<number | null>(null);
  const [activeLogTab, setActiveLogTab] = useState<"milestones" | "all" | "start" | "payment" | "wire" | "stealth" | "errors">("milestones");
  const [logSearchQuery, setLogSearchQuery] = useState("");
  const [autoScrollLogs, setAutoScrollLogs] = useState(true);
  const [soundNotification, setSoundNotification] = useState(true);
  const [isCopiedStatus, setIsCopiedStatus] = useState(false);
  const [isZoomOpen, setIsZoomOpen] = useState<boolean>(false);
  const [qrModalData, setQrModalData] = useState<{ url: string; payload?: string } | null>(null);
  const [otpValue, setOtpValue] = useState("");
  const [isSubmittingOtp, setIsSubmittingOtp] = useState(false);

  // Full log history state
  const [fullLogs, setFullLogs] = useState<any[] | null>(null);
  const [isLoadingFullLogs, setIsLoadingFullLogs] = useState(false);

  // Frame Scrubber & Carousel
  const [selectedFrameIndex, setSelectedFrameIndex] = useState<number | null>(null);
  const [isAutoCycling, setIsAutoCycling] = useState<boolean>(true);

  const logsEndRef = useRef<HTMLDivElement>(null);

  // Play audio chime when task finishes
  const hasChimedRef = useRef(false);
  useEffect(() => {
    if (taskData?.status === "complete" || taskData?.status === "completed") {
      if (!hasChimedRef.current && soundNotification) {
        hasChimedRef.current = true;
        try {
          const ctx = new (window.AudioContext || (window as any).webkitAudioContext)();
          const osc = ctx.createOscillator();
          const gain = ctx.createGain();
          osc.connect(gain);
          gain.connect(ctx.destination);
          osc.type = "sine";
          osc.frequency.setValueAtTime(587.33, ctx.currentTime); // D5
          osc.frequency.setValueAtTime(880, ctx.currentTime + 0.15); // A5
          gain.gain.setValueAtTime(0.15, ctx.currentTime);
          gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.6);
          osc.start();
          osc.stop(ctx.currentTime + 0.6);
        } catch {
          // AudioContext blocked or unsupported
        }
        toast.success(`Task #${taskId} investigation complete! Assessment report is ready.`);
      }
    }
  }, [taskData?.status, soundNotification, taskId]);

  // Auto-scroll logs
  useEffect(() => {
    if (autoScrollLogs && logsEndRef.current) {
      logsEndRef.current.scrollIntoView({ behavior: "smooth" });
    }
  }, [taskData?.recent_logs, autoScrollLogs]);

  const currentStageIndex = typeof taskData?.current_stage === "number" ? taskData.current_stage : 0;
  const progressPercent = Math.min(100, Math.max(2, Math.round((taskData?.progress || 0.05) * 100)));
  const elapsedSec = taskData?.elapsed_seconds || 0;
  const etaSec = taskData?.eta_seconds || 0;
  const discovered = taskData?.discovered_evidence || {};

  const upiCount = discovered.upis?.length || 0;
  const qrCount = discovered.qr_codes?.length || 0;
  const endpointCount = discovered.endpoints?.length || 0;
  const framesCount = taskData?.frames_count || 0;
  const latestFrameUrl = taskData?.latest_frame_url;

  const recentFrames: string[] = useMemo(() => {
    if (taskData?.recent_frame_urls && taskData.recent_frame_urls.length > 0) {
      return taskData.recent_frame_urls;
    }
    return latestFrameUrl ? [latestFrameUrl] : [];
  }, [taskData?.recent_frame_urls, latestFrameUrl]);

  const activeFrameIndex = selectedFrameIndex !== null 
    ? Math.min(selectedFrameIndex, Math.max(0, recentFrames.length - 1))
    : Math.max(0, recentFrames.length - 1);
  const activeFrameUrl = recentFrames[activeFrameIndex] || latestFrameUrl;

  const activeFrameName = useMemo(() => {
    if (!activeFrameUrl) return "";
    const parts = activeFrameUrl.split("/");
    return parts[parts.length - 1] || "";
  }, [activeFrameUrl]);

  // Gentle keyframe playback if auto-cycling is enabled
  useEffect(() => {
    if (!isAutoCycling || recentFrames.length <= 1) return;
    const timer = setInterval(() => {
      setSelectedFrameIndex((prev) => {
        if (prev === null) return 0;
        return (prev + 1) % recentFrames.length;
      });
    }, 2800);
    return () => clearInterval(timer);
  }, [isAutoCycling, recentFrames.length]);

  // Keyboard navigation for zoom modal
  useEffect(() => {
    if (!isZoomOpen || recentFrames.length === 0) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "ArrowLeft") {
        e.preventDefault();
        setIsAutoCycling(false);
        setSelectedFrameIndex((prev) => {
          const current = prev !== null ? prev : recentFrames.length - 1;
          return Math.max(0, current - 1);
        });
      } else if (e.key === "ArrowRight") {
        e.preventDefault();
        setIsAutoCycling(false);
        setSelectedFrameIndex((prev) => {
          const current = prev !== null ? prev : recentFrames.length - 1;
          return Math.min(recentFrames.length - 1, current + 1);
        });
      } else if (e.key === "Escape") {
        setIsZoomOpen(false);
      } else if (e.key === " " || e.key === "Spacebar") {
        e.preventDefault();
        setIsAutoCycling((prev) => !prev);
      }
    };

    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isZoomOpen, recentFrames.length, activeFrameIndex]);

  const handleLoadFullLogs = async () => {
    setIsLoadingFullLogs(true);
    try {
      const res = await axios.get(`/api/tasks/${taskId}/logs`);
      if (res.data?.logs) {
        setFullLogs(res.data.logs);
        toast.success(`Loaded full history (${res.data.logs.length} entries) from investigation start!`);
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to load complete task logs");
    } finally {
      setIsLoadingFullLogs(false);
    }
  };

  const sourceLogs = useMemo(() => {
    if (activeLogTab === "start") {
      if (fullLogs && fullLogs.length > 0) return fullLogs.slice(0, 50);
      if (taskData?.initial_logs && taskData.initial_logs.length > 0) return taskData.initial_logs;
      return (taskData?.recent_logs || []).slice(0, 50);
    }
    if (fullLogs && fullLogs.length > 0) return fullLogs;
    return taskData?.recent_logs || [];
  }, [activeLogTab, fullLogs, taskData?.initial_logs, taskData?.recent_logs]);

  // Filter logs with smart milestone deduplication
  const filteredLogs = useMemo(() => {
    return sourceLogs.filter((l: any) => {
      const rawMsg = l.message || "";
      const msg = rawMsg.toLowerCase();
      const lvl = (l.level || "").toUpperCase();

      if (logSearchQuery.trim()) {
        const query = logSearchQuery.toLowerCase();
        if (!msg.includes(query) && !lvl.includes(query)) {
          return false;
        }
      }

      if (activeLogTab === "milestones") {
        if (
          msg.includes("lm studio vision request to") ||
          msg.includes("failed: timed out") ||
          msg.includes("failed: <urllib") ||
          msg.includes("request to http://10.") ||
          msg.includes("generated summary for outputs")
        ) {
          return false;
        }
        const isMilestone =
          msg.includes("launching") ||
          msg.includes("stealth") ||
          msg.includes("navigating") ||
          msg.includes("seed") ||
          msg.includes("login") ||
          msg.includes("submitting") ||
          msg.includes("intercepted") ||
          msg.includes("payment") ||
          msg.includes("upi") ||
          msg.includes("qr") ||
          msg.includes("cashier") ||
          msg.includes("deposit") ||
          msg.includes("recharge") ||
          msg.includes("recording") ||
          msg.includes("hashing") ||
          msg.includes("sha-256") ||
          msg.includes("dossier") ||
          msg.includes("report") ||
          msg.includes("cloudflare") ||
          msg.includes("turnstile") ||
          msg.includes("checkbox") ||
          msg.includes("candidate") ||
          msg.includes("succeeded") ||
          msg.includes("completed") ||
          msg.includes("starting") ||
          lvl.includes("ERR");
        return isMilestone;
      }

      if (activeLogTab === "start") {
        return true;
      }
      if (activeLogTab === "payment") {
        return msg.includes("upi") || msg.includes("qr") || msg.includes("cashier") || msg.includes("deposit") || msg.includes("mule") || msg.includes("payment") || msg.includes("recharge");
      }
      if (activeLogTab === "wire") {
        return msg.includes("http") || msg.includes("post") || msg.includes("api") || msg.includes("gateway") || msg.includes("endpoint") || msg.includes("websocket");
      }
      if (activeLogTab === "stealth") {
        return msg.includes("crawl") || msg.includes("stealth") || msg.includes("playwright") || msg.includes("browser") || msg.includes("cloudflare") || msg.includes("captcha");
      }
      if (activeLogTab === "errors") {
        return lvl.includes("ERR") || lvl.includes("WARN") || msg.includes("error") || msg.includes("failed") || msg.includes("timeout");
      }
      return true;
    });
  }, [sourceLogs, activeLogTab, logSearchQuery]);

  const handleCopyStatusReport = () => {
    const stage = MILESTONE_STAGES[currentStageIndex]?.title || "Active Processing";
    const reportSnippet = `*Cyber Investigation Status: Task #${taskId}*
• Target: ${discovered.target_domain || taskData?.original_filename || "N/A"}
• Current Phase: ${stage} (${progressPercent}%)
• Elapsed: ${formatDurationMinSec(elapsedSec)} | ETA: ~${formatDurationMinSec(etaSec)}
• Discovered UPIs: ${upiCount > 0 ? discovered.upis.join(", ") : "Scanning..."}
• QR Code: ${qrCount > 0 ? "Captured & Decoded" : "Scanning..."}
• Wire Endpoints: ${endpointCount} Intercepted
• Status: Backend execution in progress.`;

    navigator.clipboard.writeText(reportSnippet);
    setIsCopiedStatus(true);
    toast.success("Investigation status summary copied to clipboard!");
    setTimeout(() => setIsCopiedStatus(false), 2500);
  };

  const handleOtpSubmit = async () => {
    if (!otpValue.trim()) return;
    setIsSubmittingOtp(true);
    try {
      await axios.post(`/api/submit_otp/${taskId}`, { otp: otpValue.trim() });
      toast.success("✔ 2FA/SMS OTP Submitted! Resuming stealth crawler...");
      setOtpValue("");
    } catch (e: any) {
      toast.error(e.response?.data?.detail || e.message || "Failed to submit OTP");
    } finally {
      setIsSubmittingOtp(false);
    }
  };

  // SVG Radial Progress Circle parameters
  const circleSize = 136;
  const strokeWidth = 9;
  const radius = (circleSize - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (progressPercent / 100) * circumference;

  return (
    <div className="space-y-5 animate-in fade-in-50 duration-300">
      {/* 1. TOP MANAGER & ASSURANCE COMMAND HEADER */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 sm:p-5 shadow-xs">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <div className="p-2.5 bg-blue-50 dark:bg-blue-950/60 rounded-xl text-blue-600 dark:text-blue-400">
              <Radio className="w-5 h-5 animate-pulse" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="text-base sm:text-lg font-extrabold text-slate-900 dark:text-slate-100 font-mono tracking-tight">
                  Task #{taskId}
                </span>
                <span className="text-xs px-2.5 py-0.5 rounded-full font-bold bg-blue-50 dark:bg-blue-950/80 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800 flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-blue-500 animate-ping" />
                  Investigation Active
                </span>
                <span className="hidden sm:inline-flex text-[11px] px-2.5 py-0.5 rounded-md font-medium bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                  Playwright Stealth V2
                </span>
                <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-0.5 rounded-md font-semibold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200/80 dark:border-blue-800/60">
                  <User className="w-3 h-3 text-blue-500" />
                  <span>Investigator: <strong>{taskData?.investigator_name || "Satyam"}</strong></span>
                  <span className="text-[10px] text-blue-500/80 font-mono">(@{taskData?.investigator_username || "satyam"})</span>
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 font-mono mt-0.5 truncate max-w-md sm:max-w-xl">
                Target: <span className="font-bold text-slate-800 dark:text-slate-200">{discovered.target_domain || taskData?.target_url || "Target Platform"}</span>
              </p>
            </div>
          </div>

          {/* Action buttons & Background assurance */}
          <div className="flex flex-wrap items-center gap-2">
            <div className="hidden md:flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 text-xs font-semibold shadow-2xs">
              <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
              <span>Daemon Safe (Tab may be closed)</span>
            </div>

            <button
              onClick={handleCopyStatusReport}
              className="px-3 py-1.5 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 text-xs font-bold transition-all flex items-center gap-1.5 cursor-pointer shadow-2xs"
              title="Copy bulleted executive status summary to clipboard"
            >
              {isCopiedStatus ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{isCopiedStatus ? "Copied" : "Copy Status"}</span>
            </button>

            <button
              onClick={() => setSoundNotification(!soundNotification)}
              className={`p-2 rounded-xl border text-xs font-bold transition-all cursor-pointer ${
                soundNotification
                  ? "bg-slate-100 dark:bg-slate-800 text-blue-600 dark:text-blue-400 border-blue-200 dark:border-blue-800"
                  : "bg-slate-50 dark:bg-slate-800/40 text-slate-400 border-slate-200 dark:border-slate-800"
              }`}
              title={soundNotification ? "Sound chime enabled on completion" : "Sound chime disabled"}
            >
              {soundNotification ? <Bell className="w-4 h-4" /> : <BellOff className="w-4 h-4" />}
            </button>

            <button
              disabled={isStopping}
              onClick={onStop}
              className="px-3.5 py-1.5 rounded-xl bg-amber-50 hover:bg-amber-100 dark:bg-amber-950/40 dark:hover:bg-amber-900/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 text-xs font-bold flex items-center gap-1.5 transition-colors cursor-pointer shadow-2xs"
              title="Halt active crawler and analysis"
            >
              {isStopping ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Square className="w-3.5 h-3.5 fill-current" />}
              <span>Stop Task</span>
            </button>
          </div>
        </div>
      </div>

      {/* 2. THE THREE PILLARS ROW: RADIAL GAUGE + EVIDENCE LEDGER + LIVE CCTV VIEWPORT */}
      <div className="grid grid-cols-1 md:grid-cols-12 gap-5">
        
        {/* PILLAR 1: CIRCULAR PROGRESS GAUGE & SMART ETA (4 Cols) */}
        <div className="md:col-span-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs flex flex-col justify-between">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
            <span className="text-xs font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Pipeline Completion
            </span>
            <span className="text-xs font-bold font-mono px-2 py-0.5 rounded-md bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300">
              Stage {Math.min(MILESTONE_STAGES.length, currentStageIndex + 1)} of {MILESTONE_STAGES.length}
            </span>
          </div>

          {/* SVG Circular Progress Ring */}
          <div className="py-4 flex flex-col items-center justify-center">
            <div className="relative" style={{ width: circleSize, height: circleSize }}>
              <svg width={circleSize} height={circleSize} className="rotate-[-90deg]">
                {/* Background Track */}
                <circle
                  cx={circleSize / 2}
                  cy={circleSize / 2}
                  r={radius}
                  stroke="currentColor"
                  strokeWidth={strokeWidth}
                  fill="transparent"
                  className="text-slate-100 dark:text-slate-800"
                />
                {/* Animated Progress Gradient Ring */}
                <circle
                  cx={circleSize / 2}
                  cy={circleSize / 2}
                  r={radius}
                  stroke="url(#progressGradient)"
                  strokeWidth={strokeWidth}
                  strokeDasharray={circumference}
                  strokeDashoffset={strokeDashoffset}
                  strokeLinecap="round"
                  fill="transparent"
                  className="transition-all duration-700 ease-out"
                />
                <defs>
                  <linearGradient id="progressGradient" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#0ea5e9" />
                    <stop offset="50%" stopColor="#2563eb" />
                    <stop offset="100%" stopColor="#10b981" />
                  </linearGradient>
                </defs>
              </svg>

              {/* Center percentage and pulse */}
              <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                <span className="text-3xl font-black text-slate-900 dark:text-slate-100 font-mono tracking-tighter">
                  {progressPercent}%
                </span>
                <span className="text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase tracking-widest mt-0.5">
                  Analyzing
                </span>
              </div>
            </div>

            <div className="mt-3 text-center px-2">
              <p className="text-xs font-extrabold text-slate-800 dark:text-slate-200">
                {MILESTONE_STAGES[currentStageIndex]?.title || "Processing Pipeline"}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 leading-snug line-clamp-1">
                {taskData?.stage_name || MILESTONE_STAGES[currentStageIndex]?.desc}
              </p>
            </div>
          </div>

          {/* Time & ETA Footer */}
          <div className="grid grid-cols-2 gap-2 pt-3 border-t border-slate-100 dark:border-slate-800 text-center">
            <div className="bg-slate-50 dark:bg-slate-800/50 p-2 rounded-xl">
              <span className="block text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase">Elapsed</span>
              <span className="text-xs font-mono font-bold text-slate-800 dark:text-slate-200 flex items-center justify-center gap-1 mt-0.5">
                <Clock className="w-3 h-3 text-slate-400" />
                {formatDurationMinSec(elapsedSec)}
              </span>
            </div>
            <div className="bg-slate-50 dark:bg-slate-800/50 p-2 rounded-xl">
              <span className="block text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase">Estimated ETA</span>
              <span className="text-xs font-mono font-bold text-blue-600 dark:text-blue-400 flex items-center justify-center gap-1 mt-0.5">
                <Sparkles className="w-3 h-3" />
                ~{formatDurationMinSec(etaSec)}
              </span>
            </div>
          </div>
        </div>

        {/* PILLAR 2: LIVE DISCOVERED EVIDENCE LEDGER (4 Cols) */}
        <div className="md:col-span-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800 mb-3">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-emerald-500" />
                <span className="text-xs font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Discovered Evidence Ledger
                </span>
              </div>
              <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
                {upiCount + qrCount + endpointCount} Artifacts
              </span>
            </div>

            {/* Live Interactive Chips */}
            <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
              {upiCount === 0 && qrCount === 0 && endpointCount === 0 ? (
                <div className="py-8 flex flex-col items-center justify-center text-center text-slate-400 dark:text-slate-500">
                  <div className="w-10 h-10 rounded-full border-2 border-dashed border-slate-300 dark:border-slate-700 flex items-center justify-center animate-spin mb-2">
                    <Radio className="w-4 h-4 text-slate-400" />
                  </div>
                  <span className="text-xs font-medium">Scanning Page & Network for Payment Details...</span>
                  <span className="text-[10px] text-slate-400 mt-1">Artifacts will appear dynamically</span>
                </div>
              ) : (
                <>
                  {/* Discovered UPI IDs */}
                  {discovered.upis?.map((upi: string, idx: number) => (
                    <div
                      key={`upi-${idx}`}
                      onClick={() => {
                        navigator.clipboard.writeText(upi);
                        toast.success(`Copied UPI: ${upi}`);
                      }}
                      className="p-2.5 rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900 flex items-center justify-between gap-2 cursor-pointer hover:border-rose-400 transition-all group"
                      title="Click to copy beneficiary UPI address"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <CreditCard className="w-4 h-4 text-rose-600 dark:text-rose-400 shrink-0" />
                        <div className="min-w-0">
                          <span className="text-[10px] font-bold text-rose-600 dark:text-rose-400 uppercase block">Beneficiary UPI ID</span>
                          <span className="text-xs font-mono font-bold text-rose-950 dark:text-rose-200 truncate block">{upi}</span>
                        </div>
                      </div>
                      <Copy className="w-3.5 h-3.5 text-rose-400 group-hover:text-rose-600 shrink-0" />
                    </div>
                  ))}

                  {/* Discovered QR Codes */}
                  {discovered.qr_codes?.map((qr: any, idx: number) => (
                    <div
                      key={`qr-${idx}`}
                      onClick={() => setQrModalData(qr)}
                      className="p-2.5 rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 flex items-center justify-between gap-2 cursor-pointer hover:border-amber-400 transition-all group"
                      title="Click to view scannable QR evidence crop"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <QrCode className="w-4 h-4 text-amber-600 dark:text-amber-400 shrink-0" />
                        <div className="min-w-0">
                          <span className="text-[10px] font-bold text-amber-600 dark:text-amber-400 uppercase block">Payment QR #{idx + 1}</span>
                          <span className="text-xs font-semibold text-amber-950 dark:text-amber-200 truncate block">Scannable NPCI UPI Crop Captured</span>
                        </div>
                      </div>
                      <Maximize2 className="w-3.5 h-3.5 text-amber-500 group-hover:text-amber-700 shrink-0" />
                    </div>
                  ))}

                  {/* Discovered Wire APIs */}
                  {discovered.endpoints?.slice(0, 3).map((ep: string, idx: number) => (
                    <div
                      key={`ep-${idx}`}
                      className="p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 flex items-center justify-between gap-2 text-[11px]"
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <Globe className="w-3.5 h-3.5 text-blue-500 shrink-0" />
                        <span className="font-mono text-slate-700 dark:text-slate-300 truncate">{ep}</span>
                      </div>
                      <span className="text-[9px] font-bold px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/60 text-blue-700 dark:text-blue-300 shrink-0">WIRE</span>
                    </div>
                  ))}

                  {/* Discovered WhatsApp/Telegram/Server Info */}
                  {discovered.server_ip && (
                    <div className="p-2 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/80 dark:border-slate-700/80 flex items-center justify-between text-[11px]">
                      <span className="text-slate-500 dark:text-slate-400">Server Recon</span>
                      <span className="font-mono font-bold text-slate-700 dark:text-slate-300">{discovered.server_ip} {discovered.hosting_isp ? `(${discovered.hosting_isp})` : ""}</span>
                    </div>
                  )}
                </>
              )}
            </div>
          </div>

          <div className="pt-3 border-t border-slate-100 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400 flex items-center justify-between">
            <span>Live Extraction Feed</span>
            <span className="font-mono font-bold text-emerald-600 dark:text-emerald-400">Syncing automatically</span>
          </div>
        </div>

        {/* PILLAR 3: LIVE CCTV VIEWPORT PREVIEW (4 Cols) */}
        <div className="md:col-span-4 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800 mb-3">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-rose-500 animate-ping" />
                <span className="text-xs font-extrabold uppercase tracking-wider text-slate-500 dark:text-slate-400">
                  Live Viewport Snapshot
                </span>
              </div>
              <div className="flex items-center gap-1.5">
                <span className="text-[11px] font-bold font-mono px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                  {framesCount > 0 ? `${framesCount} Frames` : "Connecting..."}
                </span>
              </div>
            </div>

            {/* Viewport Frame */}
            <div 
              onClick={() => activeFrameUrl && setIsZoomOpen(true)}
              className="relative aspect-video w-full rounded-xl bg-slate-950 border border-slate-800 overflow-hidden cursor-pointer group flex items-center justify-center shadow-inner"
            >
              {activeFrameUrl ? (
                <>
                  <img
                    src={activeFrameUrl}
                    alt={`Crawler Viewport ${activeFrameName}`}
                    className="w-full h-full object-cover transition-transform duration-300 group-hover:scale-105"
                  />
                  <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-transparent opacity-80" />
                  <div className="absolute top-2 left-2 flex items-center gap-1.5 text-[10px] text-white/90">
                    <span className="font-mono bg-black/70 px-2 py-0.5 rounded-md border border-white/10 flex items-center gap-1">
                      <span className="w-1.5 h-1.5 rounded-full bg-rose-500 animate-pulse" />
                      {activeFrameName || "CCTV Frame"}
                    </span>
                  </div>
                  <div className="absolute bottom-2 left-2 right-2 flex items-center justify-between text-[10px] text-white/90">
                    <span className="font-mono bg-black/60 px-2 py-0.5 rounded">
                      {selectedFrameIndex === null ? "● Live Feed" : `Frame ${activeFrameIndex + 1} of ${recentFrames.length}`}
                    </span>
                    <span 
                      onClick={(e) => {
                        e.stopPropagation();
                        if (activeFrameUrl) setIsZoomOpen(true);
                      }}
                      className="flex items-center gap-1 font-bold text-blue-300 group-hover:text-white"
                    >
                      <Maximize2 className="w-3 h-3" /> Zoom
                    </span>
                  </div>
                </>
              ) : (
                <div className="flex flex-col items-center justify-center text-center p-4">
                  <div className="relative mb-2">
                    <div className="w-10 h-10 rounded-full border border-cyan-500/30 flex items-center justify-center animate-ping" />
                    <Globe className="w-6 h-6 text-cyan-400 absolute inset-0 m-auto" />
                  </div>
                  <span className="text-xs font-mono text-cyan-300">Stealth Session Active</span>
                  <span className="text-[10px] text-slate-500 mt-1 font-mono">Streaming frames from Playwright...</span>
                </div>
              )}
            </div>

            {/* Interactive Timeline Frame Scrubber Controls */}
            {recentFrames.length > 1 && (
              <div className="mt-2.5 pt-2 border-t border-slate-100 dark:border-slate-800 space-y-1.5">
                <div className="flex items-center justify-between gap-1.5">
                  <div className="flex items-center gap-1">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setIsAutoCycling(false);
                        setSelectedFrameIndex(Math.max(0, activeFrameIndex - 1));
                      }}
                      disabled={activeFrameIndex <= 0}
                      className="p-1 rounded-md bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 text-slate-700 dark:text-slate-300 cursor-pointer transition-colors"
                      title="Previous captured frame"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                    </button>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setIsAutoCycling(false);
                        setSelectedFrameIndex(Math.min(recentFrames.length - 1, activeFrameIndex + 1));
                      }}
                      disabled={activeFrameIndex >= recentFrames.length - 1}
                      className="p-1 rounded-md bg-slate-100 dark:bg-slate-800 hover:bg-slate-200 dark:hover:bg-slate-700 disabled:opacity-30 text-slate-700 dark:text-slate-300 cursor-pointer transition-colors"
                      title="Next captured frame"
                    >
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                  </div>

                  <div className="text-[10px] font-mono font-bold text-slate-500 dark:text-slate-400">
                    <span className="text-slate-800 dark:text-slate-200">{activeFrameIndex + 1}</span>
                    <span className="text-slate-400">/{recentFrames.length}</span>
                  </div>

                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setIsAutoCycling(!isAutoCycling);
                      }}
                      className={`px-2 py-0.5 rounded-md text-[10px] font-bold font-mono transition-colors cursor-pointer flex items-center gap-1 ${
                        isAutoCycling
                          ? "bg-emerald-50 dark:bg-emerald-950/70 text-emerald-600 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-800"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400"
                      }`}
                      title="Toggle automatic frame playback"
                    >
                      {isAutoCycling ? <Pause className="w-2.5 h-2.5" /> : <Play className="w-2.5 h-2.5" />}
                      <span>{isAutoCycling ? "Cycle" : "Paused"}</span>
                    </button>

                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        setIsAutoCycling(false);
                        setSelectedFrameIndex(null);
                      }}
                      className={`px-2 py-0.5 rounded-md text-[10px] font-bold font-mono transition-colors cursor-pointer ${
                        selectedFrameIndex === null
                          ? "bg-rose-500 text-white"
                          : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200"
                      }`}
                      title="Jump directly to latest captured frame"
                    >
                      Live
                    </button>
                  </div>
                </div>

                {/* Mini Scrubber slider for fast scrubbing through frames */}
                <div className="flex items-center gap-2 px-0.5">
                  <input
                    type="range"
                    min={0}
                    max={recentFrames.length - 1}
                    value={activeFrameIndex}
                    onChange={(e) => {
                      setIsAutoCycling(false);
                      setSelectedFrameIndex(Number(e.target.value));
                    }}
                    className="w-full accent-cyan-500 dark:accent-cyan-400 cursor-pointer h-1 bg-slate-200 dark:bg-slate-800 rounded-lg"
                    title={`Scrub live frames (${activeFrameIndex + 1}/${recentFrames.length})`}
                  />
                </div>
              </div>
            )}
          </div>

          <div className="pt-3 border-t border-slate-100 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400 flex items-center justify-between">
            <span>Viewport Stream</span>
            <span className="font-mono text-slate-700 dark:text-slate-300">1080p Resolution</span>
          </div>
        </div>

      </div>

      {/* 3. 5-STAGE PIPELINE ROADMAP */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
        <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800 mb-4">
          <div className="flex items-center gap-2">
            <span className="p-1 rounded bg-blue-100 dark:bg-blue-900 text-blue-600 dark:text-blue-300 font-bold text-xs">
              <FileCheck2 className="w-3.5 h-3.5" />
            </span>
            <span className="text-xs font-extrabold uppercase tracking-wider text-slate-700 dark:text-slate-300">
              Analysis Execution Roadmap (Click any stage to drill down)
            </span>
          </div>
          <span className="text-xs font-semibold text-slate-400">
            Automated Sequential Execution
          </span>
        </div>

        {/* Horizontal 8 Milestone Cards */}
        <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5">
          {MILESTONE_STAGES.map((stage) => {
            const isCompleted = stage.id < currentStageIndex;
            const isActive = stage.id === currentStageIndex;
            const isPending = stage.id > currentStageIndex;
            const isExpanded = selectedMilestone === stage.id;

            return (
              <div
                key={stage.id}
                onClick={() => setSelectedMilestone(isExpanded ? null : stage.id)}
                className={`p-2.5 rounded-xl border text-left transition-all cursor-pointer relative min-h-[96px] flex flex-col justify-between ${
                  isActive
                    ? "bg-blue-50/70 dark:bg-blue-950/40 border-blue-400 dark:border-blue-600 ring-2 ring-blue-500/20 shadow-xs"
                    : isCompleted
                    ? "bg-emerald-50/40 dark:bg-emerald-950/20 border-emerald-300 dark:border-emerald-800/80 hover:bg-emerald-50/70"
                    : "bg-slate-50 dark:bg-slate-800/40 border-slate-200 dark:border-slate-800 opacity-70 hover:opacity-100"
                }`}
              >
                <div>
                  <div className="flex items-center justify-between mb-1.5">
                    <span className="text-[10px] font-bold font-mono text-slate-400">0{stage.id + 1}</span>
                    {isCompleted ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />
                    ) : isActive ? (
                      <Loader2 className="w-4 h-4 text-blue-600 dark:text-blue-400 animate-spin" />
                    ) : (
                      <Clock className="w-3.5 h-3.5 text-slate-400" />
                    )}
                  </div>

                  <div className="font-bold text-[11px] xl:text-xs text-slate-900 dark:text-slate-100 leading-tight line-clamp-2">
                    {stage.shortName}
                  </div>
                </div>

                <div className="mt-2 flex items-center justify-between">
                  <span
                    className={`text-[9px] font-extrabold uppercase px-1.5 py-0.5 rounded ${
                      isActive
                        ? "bg-blue-500 text-white"
                        : isCompleted
                        ? "bg-emerald-600 text-white"
                        : "bg-slate-200 dark:bg-slate-700 text-slate-600 dark:text-slate-300"
                    }`}
                  >
                    {isActive ? "Active" : isCompleted ? "Done" : "Queued"}
                  </span>
                  {isExpanded ? (
                    <ChevronUp className="w-3 h-3 text-slate-400" />
                  ) : (
                    <ChevronDown className="w-3 h-3 text-slate-400" />
                  )}
                </div>
              </div>
            );
          })}
        </div>

        {/* Milestone Expandable Detail Accordion */}
        {selectedMilestone !== null && (
          <div className="mt-4 p-4 rounded-xl bg-slate-50 dark:bg-slate-800/70 border border-slate-200 dark:border-slate-700 text-xs animate-in slide-in-from-top-2 duration-200">
            <div className="flex items-center justify-between pb-2 border-b border-slate-200 dark:border-slate-700 mb-2">
              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm">
                Stage #{selectedMilestone + 1}: {MILESTONE_STAGES[selectedMilestone]?.title}
              </span>
              <button
                onClick={() => setSelectedMilestone(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-slate-600 dark:text-slate-400 mb-3">
              {MILESTONE_STAGES[selectedMilestone]?.desc}
            </p>
            <div className="space-y-1.5">
              <span className="text-[11px] font-bold text-slate-500 dark:text-slate-400 uppercase">Sub-Task Execution Checklist:</span>
              {MILESTONE_STAGES[selectedMilestone]?.subtasks.map((st, i) => (
                <div key={i} className="flex items-center gap-2 text-slate-700 dark:text-slate-300 text-xs font-mono">
                  <span className={`w-1.5 h-1.5 rounded-full ${selectedMilestone < currentStageIndex ? "bg-emerald-500" : selectedMilestone === currentStageIndex ? "bg-blue-500 animate-pulse" : "bg-slate-400"}`} />
                  <span>{st}</span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* 4. HUMAN-IN-THE-LOOP OTP MODAL (IF TRIGGERED) */}
      {taskData?.crawler_state === "waiting_for_otp" && (
        <div className="bg-amber-50 dark:bg-amber-950/60 border-2 border-amber-400 dark:border-amber-700 p-5 rounded-2xl space-y-3 animate-in bounce-in duration-300">
          <div className="flex items-center gap-2 text-amber-900 dark:text-amber-200 font-bold text-sm">
            <AlertTriangle className="w-5 h-5 text-amber-600 dark:text-amber-400 animate-bounce" />
            <span>2FA / SMS OTP Verification Required by Target Platform</span>
          </div>
          <p className="text-xs text-amber-800 dark:text-amber-300 leading-relaxed">
            The automated crawler has submitted login credentials on the target site. A 6-digit SMS OTP was sent to the registered seed number. Please enter it below to authorize financial cashier access.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            <input
              type="text"
              value={otpValue}
              onChange={(e) => setOtpValue(e.target.value)}
              placeholder="Enter 6-Digit OTP"
              className="border border-amber-300 dark:border-amber-700 rounded-xl px-4 py-2 text-sm font-mono w-52 focus:outline-none focus:ring-2 focus:ring-amber-500 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
            />
            <button
              disabled={isSubmittingOtp || !otpValue}
              onClick={handleOtpSubmit}
              className="bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-bold text-xs px-5 py-2.5 rounded-xl transition-all cursor-pointer shadow-xs flex items-center gap-2"
            >
              {isSubmittingOtp && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
              <span>Submit OTP & Resume Crawler</span>
            </button>
          </div>
        </div>
      )}

      {/* 5. INTERACTIVE TABBED AUDIT EVENT LOG */}
      <div className="bg-slate-950 border border-slate-800 rounded-2xl p-5 font-mono shadow-inner">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-slate-800 mb-3">
          {/* Filter Tabs */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              onClick={() => setActiveLogTab("milestones")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                activeLogTab === "milestones"
                  ? "bg-blue-600 text-white shadow-xs"
                  : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
              title="Filter out routine OCR timeouts and show essential analysis milestones"
            >
              <Sparkles className="w-3 h-3" />
              <span>Key Milestones</span>
            </button>
            <button
              onClick={() => setActiveLogTab("all")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeLogTab === "all" ? "bg-slate-700 text-white" : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
            >
              Live Stream ({sourceLogs.length})
            </button>
            <button
              onClick={() => setActiveLogTab("start")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1 ${
                activeLogTab === "start" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
              title="View kickoff setup logs from minute 0"
            >
              <History className="w-3 h-3" />
              <span>From Start (Kickoff)</span>
            </button>
            <button
              onClick={() => setActiveLogTab("payment")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeLogTab === "payment" ? "bg-rose-600 text-white" : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
            >
              Payment & Accounts
            </button>
            <button
              onClick={() => setActiveLogTab("wire")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeLogTab === "wire" ? "bg-cyan-600 text-white" : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
            >
              Network Traffic
            </button>
            <button
              onClick={() => setActiveLogTab("errors")}
              className={`px-3 py-1 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                activeLogTab === "errors" ? "bg-amber-600 text-white" : "text-slate-400 hover:text-slate-200 bg-slate-900"
              }`}
            >
              Warnings
            </button>
          </div>

          {/* Action buttons, Search bar & Auto-scroll toggle */}
          <div className="flex flex-wrap items-center gap-2">
            {!fullLogs && (taskData?.total_log_count || 0) > sourceLogs.length && (
              <button
                onClick={handleLoadFullLogs}
                disabled={isLoadingFullLogs}
                className="px-2.5 py-1 rounded-lg text-[11px] font-bold border border-blue-500/40 bg-blue-950/70 text-blue-300 hover:bg-blue-900 transition-colors cursor-pointer flex items-center gap-1"
                title="Fetch full un-truncated task logs from beginning of investigation"
              >
                {isLoadingFullLogs ? <Loader2 className="w-3 h-3 animate-spin" /> : <RotateCcw className="w-3 h-3" />}
                <span>Load All ({taskData?.total_log_count})</span>
              </button>
            )}

            <div className="relative">
              <Search className="w-3.5 h-3.5 text-slate-500 absolute left-2.5 top-2.5" />
              <input
                type="text"
                value={logSearchQuery}
                onChange={(e) => setLogSearchQuery(e.target.value)}
                placeholder="Filter logs (e.g. upi, qr)..."
                className="pl-8 pr-3 py-1 bg-slate-900 border border-slate-800 rounded-lg text-xs text-slate-200 focus:outline-none focus:ring-1 focus:ring-blue-500 w-36 sm:w-44"
              />
            </div>
            <button
              onClick={() => setAutoScrollLogs(!autoScrollLogs)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-bold border transition-colors cursor-pointer ${
                autoScrollLogs
                  ? "bg-slate-800 text-emerald-400 border-emerald-500/40"
                  : "bg-slate-900 text-slate-500 border-slate-800"
              }`}
              title="Toggle automatic log scroll to bottom"
            >
              {autoScrollLogs ? "Scroll: ON" : "Scroll: OFF"}
            </button>
          </div>
        </div>

        {/* Streaming Log Lines */}
        <div className="space-y-1.5 max-h-64 overflow-y-auto pr-2 text-xs leading-relaxed select-text">
          {filteredLogs.length === 0 ? (
            <div className="text-slate-500 italic py-6 text-center">
              No log messages matching filter "{activeLogTab}"
            </div>
          ) : (
            filteredLogs.map((log: any, idx: number) => {
              const rawMsg = log.message || "";
              const cleanMsg = rawMsg.replace(/^(?:\d{4}-\d{2}-\d{2}\s+)?\d{2}:\d{2}:\d{2}(?:,\d+)?\s+\[[A-Z]+\]\s*/, "");
              const isErr = log.level === "ERROR";
              const isWarn = log.level === "WARNING" || log.level === "WARN";
              const isPay = cleanMsg.toLowerCase().includes("upi") || cleanMsg.toLowerCase().includes("qr");
              const isSuccess = cleanMsg.includes("✔") || cleanMsg.includes("succeeded");
              
              const levelColor = isErr
                ? "text-rose-400 font-bold"
                : isWarn
                ? "text-amber-400 font-bold"
                : isSuccess
                ? "text-emerald-400 font-bold"
                : isPay
                ? "text-rose-300 font-bold"
                : "text-cyan-400";

              return (
                <div key={idx} className="flex items-start gap-2 hover:bg-slate-900/60 px-1.5 py-0.5 rounded transition-colors font-mono">
                  <span className="text-slate-500 shrink-0 text-[11px]">{log.time || "00:00:00"}</span>
                  <span className={`shrink-0 text-[11px] ${levelColor}`}>[{log.level || "INFO"}]</span>
                  <span className="text-slate-300 break-all">{cleanMsg}</span>
                </div>
              );
            })
          )}
          <div ref={logsEndRef} />
        </div>
      </div>

      {/* 6. MODAL: QR CODE INSTANT INSPECTOR */}
      {qrModalData && (
        <div className="fixed inset-0 z-50 bg-black/80 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-lg w-full p-6 space-y-4 shadow-2xl animate-in zoom-in-95">
            <div className="flex items-center justify-between pb-3 border-b border-slate-100 dark:border-slate-800">
              <span className="font-bold text-slate-900 dark:text-slate-100 flex items-center gap-2">
                <QrCode className="w-5 h-5 text-amber-500" />
                Decoded Cashier Payment QR Evidence
              </span>
              <button
                onClick={() => setQrModalData(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="flex flex-col items-center justify-center p-4 bg-slate-50 dark:bg-slate-800/60 rounded-xl">
              {qrModalData.url ? (
                <img
                  src={qrModalData.url}
                  alt="Scannable QR Crop"
                  className="w-48 h-48 object-contain rounded-lg border border-slate-200 dark:border-slate-700 bg-white p-2 shadow-xs"
                />
              ) : (
                <div className="w-48 h-48 bg-slate-200 dark:bg-slate-700 rounded-lg flex items-center justify-center text-slate-400">
                  QR Image Captured in Video
                </div>
              )}
              <span className="text-xs font-bold text-blue-600 dark:text-blue-400 mt-2">
                ✔ SCANNABLE QR CODE ARTIFACT
              </span>
            </div>

            {qrModalData.payload && (
              <div className="space-y-1">
                <span className="text-[11px] font-bold text-slate-500 uppercase">Decoded NPCI UPI Payload:</span>
                <pre className="p-2.5 rounded-lg bg-slate-100 dark:bg-slate-800 text-[11px] font-mono text-slate-800 dark:text-slate-200 break-all select-all whitespace-pre-wrap">
                  {qrModalData.payload}
                </pre>
              </div>
            )}

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setQrModalData(null)}
                className="px-4 py-2 bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 rounded-xl text-xs font-bold hover:opacity-90"
              >
                Close Inspector
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 7. MODAL: FULLSCREEN VIEWPORT INSPECTOR WITH INTERACTIVE CAROUSEL */}
      {isZoomOpen && (
        <div 
          className="fixed inset-0 z-50 bg-black/90 backdrop-blur-md flex items-center justify-center p-3 sm:p-6"
          onClick={() => setIsZoomOpen(false)}
        >
          <div 
            className="bg-slate-950 border border-slate-800 rounded-2xl max-w-6xl w-full p-4 sm:p-5 space-y-3.5 shadow-2xl animate-in zoom-in-95 flex flex-col max-h-[96vh]"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Modal Header */}
            <div className="flex items-center justify-between pb-3 border-b border-slate-800 text-white">
              <div className="flex items-center gap-2.5 flex-wrap">
                <Globe className="w-4 h-4 text-cyan-400" />
                <span className="font-bold text-sm tracking-wide">
                  Live Viewport Inspection — Task #{taskId}
                </span>
                {activeFrameName && (
                  <span className="font-mono text-xs px-2.5 py-0.5 rounded-md bg-slate-900 border border-slate-800 text-cyan-300 font-semibold">
                    {activeFrameName}
                  </span>
                )}
                {selectedFrameIndex === null ? (
                  <span className="font-mono text-[10px] font-bold px-2 py-0.5 rounded-full bg-rose-950/80 border border-rose-800 text-rose-300 flex items-center gap-1.5 animate-pulse">
                    <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                    LIVE FEED STREAM
                  </span>
                ) : (
                  <span className="font-mono text-[10px] font-semibold px-2 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-300">
                    Paused Frame
                  </span>
                )}
              </div>

              <div className="flex items-center gap-3">
                <span className="hidden md:inline-block text-[11px] text-slate-500 font-mono">
                  Keys: <kbd className="px-1 py-0.5 bg-slate-900 rounded border border-slate-800 text-slate-400">←</kbd> <kbd className="px-1 py-0.5 bg-slate-900 rounded border border-slate-800 text-slate-400">→</kbd> to scrub • <kbd className="px-1 py-0.5 bg-slate-900 rounded border border-slate-800 text-slate-400">Esc</kbd> to close
                </span>
                <button
                  onClick={() => setIsZoomOpen(false)}
                  className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 border border-transparent hover:border-slate-800 transition cursor-pointer"
                  title="Close Inspector (Esc)"
                >
                  <X className="w-5 h-5" />
                </button>
              </div>
            </div>

            {/* Modal Image Viewport with Floating Prev/Next Controls */}
            <div className="relative flex-1 min-h-[350px] max-h-[72vh] overflow-hidden rounded-xl bg-black flex items-center justify-center border border-slate-900 shadow-inner group">
              {activeFrameUrl ? (
                <img
                  src={activeFrameUrl}
                  alt={`High-Res Inspection Frame ${activeFrameName}`}
                  className="max-h-[72vh] w-auto max-w-full object-contain select-none transition-all duration-150"
                />
              ) : (
                <div className="flex flex-col items-center justify-center text-center p-6 text-slate-500">
                  <Globe className="w-8 h-8 text-slate-700 mb-2 animate-spin" />
                  <span className="font-mono text-xs">Waiting for crawler viewport frames...</span>
                </div>
              )}

              {/* Floating Prev Button */}
              {recentFrames.length > 1 && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setIsAutoCycling(false);
                    setSelectedFrameIndex(Math.max(0, activeFrameIndex - 1));
                  }}
                  disabled={activeFrameIndex <= 0}
                  className="absolute left-3 top-1/2 -translate-y-1/2 p-3 rounded-full bg-slate-950/80 hover:bg-slate-900 text-white/90 hover:text-white border border-slate-700/80 disabled:opacity-20 disabled:cursor-not-allowed transition-all backdrop-blur-md cursor-pointer shadow-xl hover:scale-105"
                  title="Previous Frame (Left Arrow)"
                >
                  <ChevronLeft className="w-6 h-6" />
                </button>
              )}

              {/* Floating Next Button */}
              {recentFrames.length > 1 && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    setIsAutoCycling(false);
                    setSelectedFrameIndex(Math.min(recentFrames.length - 1, activeFrameIndex + 1));
                  }}
                  disabled={activeFrameIndex >= recentFrames.length - 1}
                  className="absolute right-3 top-1/2 -translate-y-1/2 p-3 rounded-full bg-slate-950/80 hover:bg-slate-900 text-white/90 hover:text-white border border-slate-700/80 disabled:opacity-20 disabled:cursor-not-allowed transition-all backdrop-blur-md cursor-pointer shadow-xl hover:scale-105"
                  title="Next Frame (Right Arrow)"
                >
                  <ChevronRight className="w-6 h-6" />
                </button>
              )}

              {/* Bottom In-Image Badge */}
              <div className="absolute bottom-3 left-4 right-4 flex items-center justify-between text-xs text-white/90 pointer-events-none">
                <span className="font-mono bg-black/75 backdrop-blur-md px-3 py-1 rounded-md border border-white/10">
                  {selectedFrameIndex === null ? "● Streaming Live" : `Viewing Frame ${activeFrameIndex + 1} of ${recentFrames.length}`}
                </span>
                <span className="font-mono text-[11px] bg-black/75 backdrop-blur-md px-3 py-1 rounded-md border border-white/10 text-slate-300">
                  Target: {discovered.target_domain || "Active Web Session"}
                </span>
              </div>
            </div>

            {/* Modal Bottom Carousel, Scrubber & Controls Toolbar */}
            <div className="flex flex-wrap items-center justify-between gap-3 pt-2.5 border-t border-slate-800 text-xs text-slate-300">
              {/* Prev / Next & Counter */}
              <div className="flex items-center gap-2">
                <button
                  onClick={() => {
                    setIsAutoCycling(false);
                    setSelectedFrameIndex(Math.max(0, activeFrameIndex - 1));
                  }}
                  disabled={activeFrameIndex <= 0}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white border border-slate-700/80 disabled:opacity-30 disabled:cursor-not-allowed flex items-center gap-1 font-semibold transition cursor-pointer"
                  title="Previous Frame"
                >
                  <ChevronLeft className="w-4 h-4" /> Prev
                </button>

                <div className="px-3 py-1 font-mono text-xs font-bold bg-slate-900/90 border border-slate-800 rounded-lg text-slate-200">
                  <span className="text-cyan-400 font-extrabold">{activeFrameIndex + 1}</span>
                  <span className="text-slate-500"> / {recentFrames.length}</span>
                </div>

                <button
                  onClick={() => {
                    setIsAutoCycling(false);
                    setSelectedFrameIndex(Math.min(recentFrames.length - 1, activeFrameIndex + 1));
                  }}
                  disabled={activeFrameIndex >= recentFrames.length - 1}
                  className="px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-white border border-slate-700/80 disabled:opacity-30 disabled:cursor-not-allowed flex items-center gap-1 font-semibold transition cursor-pointer"
                  title="Next Frame"
                >
                  Next <ChevronRight className="w-4 h-4" />
                </button>
              </div>

              {/* Timeline Scrubber Slider across all frames */}
              {recentFrames.length > 1 && (
                <div className="flex items-center gap-2.5 flex-1 min-w-[200px] max-w-lg mx-2">
                  <span className="text-[10px] font-mono text-slate-500">1</span>
                  <input
                    type="range"
                    min={0}
                    max={recentFrames.length - 1}
                    value={activeFrameIndex}
                    onChange={(e) => {
                      setIsAutoCycling(false);
                      setSelectedFrameIndex(Number(e.target.value));
                    }}
                    className="w-full accent-cyan-400 cursor-pointer h-1.5 bg-slate-800 rounded-lg"
                    title={`Scrub timeline (frame ${activeFrameIndex + 1} of ${recentFrames.length})`}
                  />
                  <span className="text-[10px] font-mono text-slate-500">{recentFrames.length}</span>
                </div>
              )}

              {/* Auto-Cycle, Live, and Close Buttons */}
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setIsAutoCycling(!isAutoCycling)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold font-mono transition flex items-center gap-1.5 cursor-pointer ${
                    isAutoCycling
                      ? "bg-emerald-950 text-emerald-300 border border-emerald-700"
                      : "bg-slate-900 hover:bg-slate-800 text-slate-300 border border-slate-700"
                  }`}
                  title="Toggle continuous frame cycle playback"
                >
                  {isAutoCycling ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                  <span>{isAutoCycling ? "Cycle" : "Paused"}</span>
                </button>

                <button
                  onClick={() => {
                    setIsAutoCycling(false);
                    setSelectedFrameIndex(null);
                  }}
                  className={`px-3 py-1.5 rounded-lg text-xs font-bold font-mono transition flex items-center gap-1.5 cursor-pointer ${
                    selectedFrameIndex === null
                      ? "bg-rose-600 text-white shadow-lg shadow-rose-900/30"
                      : "bg-slate-900 hover:bg-slate-800 text-slate-400 border border-slate-700 hover:text-white"
                  }`}
                  title="Jump to newest live frame"
                >
                  <span className="w-2 h-2 rounded-full bg-rose-300 animate-pulse" />
                  Live
                </button>

                <button
                  onClick={() => setIsZoomOpen(false)}
                  className="px-4 py-1.5 bg-slate-800 hover:bg-slate-700 text-white rounded-lg font-bold transition ml-1 cursor-pointer"
                >
                  Close
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
