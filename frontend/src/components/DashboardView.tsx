"use client";

import { useEffect, useState, useRef } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import axios from "axios";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Loader2,
  Video,
  BarChart2,
  Clock,
  Target,
  CreditCard,
  Search,
  FileText,
  Sun,
  Moon,
  RotateCcw,
  UploadCloud,
  Square,
  Trash2,
  Zap,
  Globe,
  Smartphone,
  Landmark,
  Film,
  Radio,
  Layers,
  QrCode,
  AlertTriangle,
  Sparkles,
  User,
  Share2,
  Radar,
  ExternalLink,
  Copy,
  Check,
  Workflow,
  Users
} from "lucide-react";
import { toast } from "sonner";

import { formatDurationMinSec } from "@/lib/utils";
import { useDashboardMetrics } from "@/hooks/useDashboardMetrics";
import { OverviewTab } from "./tabs/OverviewTab";
import { SegmentExplorerTab } from "./tabs/SegmentExplorerTab";
import { ReportsTab } from "./tabs/ReportsTab";
import { DocxReportTab } from "./tabs/DocxReportTab";
import { WorkflowDiagramTab } from "./tabs/WorkflowDiagramTab";
import { SimilarityTab } from "./tabs/SimilarityTab";
import { SecurityTab } from "./tabs/SecurityTab";
import { ApiCaptureTab } from "./tabs/ApiCaptureTab";
import { OsintTab } from "./tabs/OsintTab";
import { ApkTab } from "./tabs/ApkTab";
import { BankingIntelligenceTab } from "./tabs/BankingIntelligenceTab";
import { OcrSearchTab } from "./tabs/OcrSearchTab";
import { TimingMetricsTab } from "./tabs/TimingMetricsTab";
import { AffiliateRadarTab } from "./tabs/AffiliateRadarTab";
import { MirrorRadarTab } from "./tabs/MirrorRadarTab";

import { WebInvestigatorView } from "./operations/WebInvestigatorView";
import { ManualUploadView } from "./operations/ManualUploadView";
import { OgPratsMonitorView } from "./operations/OgPratsMonitorView";
import { PastReportsArchiveView } from "./operations/PastReportsArchiveView";
import { BenchmarkView } from "./operations/BenchmarkView";
import { UserManagementView } from "./operations/UserManagementView";
import { UserbaseLookupView } from "./operations/UserbaseLookupView";
import { ActiveInvestigationHUD } from "./investigation/ActiveInvestigationHUD";
import { useAuth } from "@/context/AuthContext";

export function extractTargetWebsite(taskData: any, summaryData: any) {
  const rawUrl =
    taskData?.target_url ||
    summaryData?.metadata?.crawler_forensics?.url ||
    taskData?.discovered_evidence?.target_domain ||
    "";

  let domain = summaryData?.metadata?.crawler_forensics?.domain || "";
  let fullUrl = rawUrl;

  if (rawUrl) {
    try {
      const parsed = new URL(rawUrl.startsWith("http") ? rawUrl : `https://${rawUrl}`);
      domain = domain || parsed.hostname.replace(/^www\./, "");
      fullUrl = parsed.href;
    } catch {
      const m = rawUrl.match(/(?:https?:\/\/)?(?:www\.)?([a-zA-Z0-9-]+\.[a-zA-Z0-9.-]+)/);
      if (m) domain = domain || m[1];
    }
  }

  if (!domain) {
    const fn = taskData?.original_filename || summaryData?.original_filename || "";
    const cleanFn = fn.replace(/^\d+_/, "").replace(/\.(webm|mp4|mov|avi)$/i, "");
    if (cleanFn.includes(".")) {
      domain = cleanFn.replace(/^www\./, "");
    }
  }

  if (!fullUrl && domain) {
    fullUrl = `https://${domain}`;
  }

  return {
    domain: domain || null,
    fullUrl: fullUrl || null,
    hasAffiliateTag: fullUrl ? /[?&](btag|ref|affid|tag|partner)=/i.test(fullUrl) : false
  };
}

export default function DashboardView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const taskId = searchParams.get("task");
  const activeView = searchParams.get("view") || "crawler";
  const currentTab = searchParams.get("tab") || "overview";
  const { users } = useAuth();

  const handleTabChange = (val: string) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", val);
    router.push(`/?${params.toString()}`, { scroll: false });
  };
  
  const [taskData, setTaskData] = useState<any>(null);
  const [summaryData, setSummaryData] = useState<any>(null);
  const { currentUser } = useAuth();
  const [isLoading, setIsLoading] = useState(false);
  const [isDarkMode, setIsDarkMode] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isAttachingVideo, setIsAttachingVideo] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isReinvestigating, setIsReinvestigating] = useState(false);
  const [copiedTarget, setCopiedTarget] = useState(false);
  const videoInputRef = useRef<HTMLInputElement>(null);

  const handleReinvestigate = async () => {
    if (!taskId) return;
    const targetLabel = taskData?.original_filename || `Task #${taskId}`;
    const confirmMsg =
      `⚡ LAUNCH NEW INVESTIGATION CASE?\n\n` +
      `Are you sure you want to spawn a brand new investigation case for ${targetLabel} (Task #${taskId})?\n\n` +
      `• Target URL / Domain and Complaint metadata will be used for a fresh crawl.\n` +
      `• A new Case ID will be assigned and autonomous recording will begin.\n` +
      `• Existing assessment report & evidence for Task #${taskId} will remain 100% SAFE and PRESERVED.\n\n` +
      `Click OK to proceed, or Cancel to abort.`;

    if (!window.confirm(confirmMsg)) {
      return;
    }

    setIsReinvestigating(true);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/reinvestigate`, null, {
        params: {
          investigator_name: currentUser?.name || "Ajay Kumar",
          investigator_username: currentUser?.username || "ajay"
        }
      });
      const newId = res.data?.new_task_id;
      toast.success(res.data?.message || `Spawned fresh investigation Case #${newId}!`);
      if (newId) {
        router.push(`/?task=${newId}`);
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to launch new investigation.");
    } finally {
      setIsReinvestigating(false);
    }
  };

  const handleStopTask = async () => {
    if (!taskId) return;
    if (!window.confirm(`Are you sure you want to stop the active investigation for Task #${taskId}?`)) {
      return;
    }
    setIsStopping(true);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/stop`);
      toast.success(res.data?.message || `Task #${taskId} investigation halted.`);
      setTaskData((prev: any) => ({
        ...prev,
        status: "error",
        error_message: "Investigation halted by user."
      }));
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to stop task.");
    } finally {
      setIsStopping(false);
    }
  };

  const handleDeleteTask = async () => {
    if (!taskId) return;
    const confirmDelete = window.confirm(
      `⚠️ WARNING: Are you sure you want to PERMANENTLY DELETE Task #${taskId} and all its evidence, video files, and reports?\n\nThis action cannot be undone.`
    );
    if (!confirmDelete) return;

    setIsDeleting(true);
    try {
      const res = await axios.delete(`/api/tasks/${taskId}`);
      toast.success(res.data?.message || `Task #${taskId} permanently deleted.`);
      router.push("/?view=reports");
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to delete task.");
      setIsDeleting(false);
    }
  };

  const handleAttachVideo = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file || !taskId) return;
    setIsAttachingVideo(true);
    const formData = new FormData();
    formData.append("file", file);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/upload-video`, formData, {
        headers: { "Content-Type": "multipart/form-data" }
      });
      toast.success(res.data?.message || `Video attached to Task #${taskId}! Starting analysis...`);
      setTaskData((prev: any) => ({
        ...prev,
        status: "processing",
        progress: 0.05,
        error_message: null
      }));
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to attach video.");
    } finally {
      setIsAttachingVideo(false);
      if (videoInputRef.current) videoInputRef.current.value = "";
    }
  };

  const handleRetry = async (forceRecrawl: boolean = false) => {
    if (!taskId) return;
    setIsRetrying(true);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/retry${forceRecrawl ? "?force_recrawl=true" : ""}`);
      toast.success(res.data?.message || `Task #${taskId} investigation restarted!`);
      // Update local task state immediately so UI flips to processing
      setTaskData((prev: any) => ({
        ...prev,
        status: "processing",
        progress: 0.05,
        error_message: null
      }));
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || "Failed to restart investigation.");
    } finally {
      setIsRetrying(false);
    }
  };

  useEffect(() => {
    if (!taskId) return;

    let interval: NodeJS.Timeout;
    const loadData = async () => {
      try {
        const taskRes = await axios.get(`/api/status/${taskId}`);
        setTaskData(taskRes.data);
        
        if (taskRes.data.status === "complete" || taskRes.data.status === "completed") {
          const summaryRes = await axios.get(`/api/analyses/${taskId}/summary`);
          setSummaryData(summaryRes.data);
        } else {
          setSummaryData(null);
        }
      } catch (err) {
        console.error(err);
      }
    };

    setIsLoading(true);
    loadData().finally(() => setIsLoading(false));
    
    interval = setInterval(() => {
      if (taskData?.status !== "complete") {
        loadData();
      }
    }, 3000);

    return () => clearInterval(interval);
  }, [taskId, taskData?.status]);

  const metrics = useDashboardMetrics(summaryData);

  useEffect(() => {
    const savedTheme = localStorage.getItem("theme");
    if (savedTheme === "dark") {
      setIsDarkMode(true);
      document.documentElement.classList.add("dark");
    }
  }, []);

  const toggleDarkMode = () => {
    setIsDarkMode((prev) => {
      const next = !prev;
      if (next) {
        document.documentElement.classList.add("dark");
        localStorage.setItem("theme", "dark");
      } else {
        document.documentElement.classList.remove("dark");
        localStorage.setItem("theme", "light");
      }
      return next;
    });
  };

  // Top Section Switcher Component (Enterprise segmented pills)
  const TopSectionSwitcher = () => (
    <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-200/90 dark:border-slate-800 mb-6">
      <div className="flex items-center gap-1.5 bg-slate-200/60 dark:bg-slate-900/80 p-1 rounded-xl border border-slate-200/80 dark:border-slate-800">
        <button
          onClick={() => router.push("/?view=crawler")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "crawler"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <Globe className="w-3.5 h-3.5" />
          <span>Web Investigator</span>
        </button>
        <button
          onClick={() => router.push("/?view=upload")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "upload"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <UploadCloud className="w-3.5 h-3.5" />
          <span>Manual Evidence Upload</span>
        </button>
        <button
          onClick={() => router.push("/?view=og_prats")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "og_prats"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <Radio className="w-3.5 h-3.5" />
          <span>OG-PRATS Web Monitor</span>
        </button>
        <button
          onClick={() => router.push("/?view=reports")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "reports"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <FileText className="w-3.5 h-3.5" />
          <span>Past Reports Library</span>
        </button>
        <button
          onClick={() => router.push("/?view=benchmark")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "benchmark"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <Sparkles className="w-3.5 h-3.5" />
          <span>Seed Benchmark Suite</span>
        </button>
        <button
          onClick={() => router.push("/?view=userbase_lookup")}
          className={`px-3.5 py-1.5 rounded-lg text-xs font-semibold transition-all flex items-center gap-1.5 cursor-pointer ${
            !taskId && activeView === "userbase_lookup"
              ? "bg-white dark:bg-slate-800 text-blue-600 dark:text-blue-400 shadow-xs font-bold"
              : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-100 hover:bg-white/50 dark:hover:bg-slate-800/40"
          }`}
        >
          <Globe className="w-3.5 h-3.5" />
          <span>Userbase Lookup</span>
        </button>
      </div>
    </div>
  );

  // If no task is selected, render the active Operations view
  if (!taskId) {
    return (
      <div className="space-y-4 pb-3 font-sans">
        <TopSectionSwitcher />
        {activeView === "crawler" && <WebInvestigatorView />}
        {activeView === "upload" && <ManualUploadView />}
        {activeView === "og_prats" && <OgPratsMonitorView />}
        {activeView === "reports" && <PastReportsArchiveView />}
        {activeView === "benchmark" && <BenchmarkView />}
        {activeView === "users" && <UserManagementView />}
        {activeView === "userbase_lookup" && <UserbaseLookupView />}
      </div>
    );
  }

  if (isLoading && !taskData) {
    return (
      <div className="space-y-6 pb-20 font-sans">
        <TopSectionSwitcher />
        <div className="flex items-center justify-center h-[50vh]">
          <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
        </div>
      </div>
    );
  }

  const isProcessing = taskData?.status === "processing";
  const isError = taskData?.status === "error";
  const targetInfo = extractTargetWebsite(taskData, summaryData);

  return (
    <div className="space-y-6 pb-20 font-sans">
      <TopSectionSwitcher />

      <div className="mb-6 bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800/90 p-5 rounded-2xl shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h1 className="font-extrabold text-2xl tracking-tight text-slate-900 dark:text-white flex items-center gap-2">
              <Globe className="w-5 h-5 text-blue-600 dark:text-blue-400" /> Gaming Website Analysis
            </h1>
            <span className="font-mono text-xs text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/60 px-3 py-1 rounded-full border border-blue-200 dark:border-blue-800 font-bold">
              Task #{taskData?.id || taskId || "unknown"}
            </span>
            <span className="font-sans text-xs text-blue-800 dark:text-blue-200 bg-blue-50 dark:bg-blue-950/70 px-3 py-1 rounded-full border border-blue-200 dark:border-blue-800 font-semibold flex items-center gap-1.5 shadow-2xs">
              <User className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
              <span>Investigator: <strong className="text-slate-900 dark:text-white font-bold">{taskData?.investigator_name || summaryData?.investigator_name || "Satyam"}</strong></span>
            </span>
            {targetInfo.domain && (
              <a
                href={targetInfo.fullUrl || `https://${targetInfo.domain}`}
                target="_blank"
                rel="noopener noreferrer"
                className="font-sans text-xs text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/70 hover:bg-blue-100 dark:hover:bg-blue-900/60 px-3 py-1 rounded-full border border-blue-200 dark:border-blue-800 font-semibold flex items-center gap-1.5 shadow-2xs transition-colors group cursor-pointer"
                title={`Visit investigated website: ${targetInfo.fullUrl || targetInfo.domain}`}
              >
                <Globe className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400 group-hover:scale-110 transition-transform" />
                <span>Target: <strong className="font-mono text-slate-900 dark:text-white font-bold">{targetInfo.domain}</strong></span>
                <ExternalLink className="w-3 h-3 text-blue-500 opacity-70 group-hover:opacity-100" />
              </a>
            )}
            {isProcessing && (
              <span className="font-mono text-xs text-blue-700 dark:text-blue-300 bg-blue-50 dark:bg-blue-950/60 px-3 py-1 rounded-full border border-blue-200 dark:border-blue-800 font-bold animate-pulse">
                Processing {Math.round((taskData.progress || 0) * 100)}%
              </span>
            )}
            {isError && (
              <span className="font-mono text-xs text-rose-700 dark:text-rose-300 bg-rose-50 dark:bg-rose-950/60 px-3 py-1 rounded-full border border-rose-200 dark:border-rose-800 font-bold">
                ⚠️ Execution Halted
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {isProcessing && (
              <button
                disabled={isStopping}
                onClick={handleStopTask}
                className="bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-bold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
                title="Halt active crawler / processing worker"
              >
                {isStopping ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Square className="w-3.5 h-3.5 fill-current" />}
                <span>Stop Investigation</span>
              </button>
            )}

            {!isProcessing && !isError && (
              <>
                <button
                  disabled={isReinvestigating}
                  onClick={handleReinvestigate}
                  className="bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-700/80 font-semibold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-all shadow-2xs cursor-pointer"
                  title="Spawn fresh investigation Case # for this target while keeping current report"
                >
                  {isReinvestigating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <RotateCcw className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />}
                  <span>Re-investigate (New Case)</span>
                </button>
                <button
                  onClick={() => handleTabChange("reports")}
                  className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-4 py-2 rounded-xl flex items-center gap-1.5 transition-all shadow-xs hover:shadow-md cursor-pointer"
                >
                  <FileText className="w-3.5 h-3.5" />
                  <span>Jump to Assessment Report</span>
                </button>
              </>
            )}

            <button
              disabled={isDeleting}
              onClick={handleDeleteTask}
              className="bg-transparent hover:bg-rose-50 dark:hover:bg-rose-950/40 text-slate-400 hover:text-rose-600 border border-transparent hover:border-rose-200 dark:hover:border-rose-900/60 font-medium text-xs px-3 py-2 rounded-xl flex items-center gap-1.5 transition-colors cursor-pointer"
              title="Permanently remove case and all analysis files"
            >
              {isDeleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
              <span>Delete Case</span>
            </button>
          </div>
        </div>

        {targetInfo.domain && (
          <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 rounded-xl bg-gradient-to-r from-blue-50/90 via-slate-50 to-indigo-50/80 dark:from-slate-800/80 dark:via-slate-800/50 dark:to-blue-950/40 border border-blue-200/70 dark:border-blue-800/60 shadow-2xs">
            <div className="flex flex-wrap items-center gap-2.5 min-w-0">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
                <Globe className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                Investigated Website:
              </span>
              <a
                href={targetInfo.fullUrl || `https://${targetInfo.domain}`}
                target="_blank"
                rel="noopener noreferrer"
                className="font-mono font-black text-sm text-blue-700 dark:text-blue-300 hover:text-blue-800 dark:hover:text-blue-200 underline decoration-blue-300 dark:decoration-blue-700 underline-offset-2 flex items-center gap-1.5 transition-colors cursor-pointer"
                title="Open investigated website in a new tab"
              >
                <span>{targetInfo.domain}</span>
                <ExternalLink className="w-3.5 h-3.5 text-blue-500" />
              </a>
              {targetInfo.hasAffiliateTag && (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-md bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300 border border-amber-300/70 dark:border-amber-800">
                  Affiliate Ingress Funnel
                </span>
              )}
              <span className="text-slate-300 dark:text-slate-700 hidden md:inline">•</span>
              <span className="text-[11px] font-mono text-slate-500 dark:text-slate-400 truncate max-w-[260px] md:max-w-[460px] lg:max-w-[620px]" title={targetInfo.fullUrl || ""}>
                {targetInfo.fullUrl}
              </span>
            </div>

            <div className="flex items-center gap-2 shrink-0">
              <button
                type="button"
                onClick={() => {
                  if (targetInfo.fullUrl) {
                    navigator.clipboard.writeText(targetInfo.fullUrl);
                    setCopiedTarget(true);
                    setTimeout(() => setCopiedTarget(false), 2000);
                    toast.success("Target URL copied to clipboard!");
                  }
                }}
                className="px-2.5 py-1 text-[11px] font-semibold text-slate-600 dark:text-slate-300 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg hover:bg-slate-50 dark:hover:bg-slate-800 transition-colors flex items-center gap-1 shadow-2xs cursor-pointer"
                title="Copy full target URL to clipboard"
              >
                {copiedTarget ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3 text-slate-400" />}
                <span>{copiedTarget ? "Copied" : "Copy URL"}</span>
              </button>
              <a
                href={targetInfo.fullUrl || `https://${targetInfo.domain}`}
                target="_blank"
                rel="noopener noreferrer"
                className="px-3 py-1 text-xs font-bold text-white bg-blue-600 hover:bg-blue-700 rounded-lg transition-all flex items-center gap-1.5 shadow-xs cursor-pointer"
                title="Directly visit the investigated website in a new tab"
              >
                <span>Visit Website</span>
                <ExternalLink className="w-3.5 h-3.5" />
              </a>
            </div>
          </div>
        )}

        {!isProcessing && metrics && (
          <div className="flex flex-wrap items-center gap-2 text-xs font-medium pt-1">
            {targetInfo.domain && (
              <a
                href={targetInfo.fullUrl || `https://${targetInfo.domain}`}
                target="_blank"
                rel="noopener noreferrer"
                className="flex items-center gap-1.5 bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 hover:bg-blue-100 dark:hover:bg-blue-900/60 px-3 py-1 rounded-lg font-mono text-[11px] border border-blue-200/80 dark:border-blue-800 transition-colors cursor-pointer group"
                title={`Visit ${targetInfo.domain}`}
              >
                <Globe className="w-3.5 h-3.5 text-blue-500 group-hover:scale-110 transition-transform" />
                <span className="font-bold">{targetInfo.domain}</span>
                <ExternalLink className="w-3 h-3 opacity-60 group-hover:opacity-100" />
              </a>
            )}
            <div className="flex items-center gap-1.5 bg-slate-100/90 dark:bg-slate-800/80 text-slate-800 dark:text-slate-200 px-3 py-1 rounded-lg font-mono text-[11px] border border-slate-200/60 dark:border-slate-700/60">
              <FileText className="w-3.5 h-3.5 text-slate-400" />
              <span className="font-bold">{taskData?.original_filename || summaryData?.original_filename || "Video File"}</span>
            </div>
            <div className="flex items-center gap-1.5 bg-slate-50 dark:bg-slate-800/60 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-lg border border-slate-200/60 dark:border-slate-700/60 text-[11px] font-mono">
              <Layers className="w-3.5 h-3.5 text-slate-400" />
              <span>{metrics.segmentCount} {metrics.segmentCount === 1 ? "segment" : "segments"}</span>
            </div>
            <div className="flex items-center gap-1.5 bg-slate-50 dark:bg-slate-800/60 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-lg border border-slate-200/60 dark:border-slate-700/60 text-[11px] font-mono">
              <Clock className="w-3.5 h-3.5 text-slate-400" />
              <span>{formatDurationMinSec(metrics.totalDuration)} duration</span>
            </div>
            <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-mono ${
              metrics.totalQrCodes > 0 
                ? "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800" 
                : "bg-slate-50 text-slate-600 border-slate-200/60 dark:bg-slate-800/60 dark:text-slate-300 dark:border-slate-700/60"
            }`}>
              <QrCode className="w-3.5 h-3.5" />
              <span>{metrics.totalQrCodes} QR {metrics.totalQrCodes === 1 ? "detection" : "detections"}</span>
            </div>
            <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-lg border text-[11px] font-mono ${
              metrics.failedTxTimes.length > 0 
                ? "bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-800" 
                : "bg-slate-50 text-slate-600 border-slate-200/60 dark:bg-slate-800/60 dark:text-slate-300 dark:border-slate-700/60"
            }`}>
              <AlertTriangle className="w-3.5 h-3.5" />
              <span>{metrics.failedTxTimes.length} failed {metrics.failedTxTimes.length === 1 ? "transaction" : "transactions"}</span>
            </div>
          </div>
        )}

        {isProcessing && (
          <div className="mt-4 w-full">
            <ActiveInvestigationHUD
              taskId={taskId}
              taskData={taskData}
              onStop={handleStopTask}
              isStopping={isStopping}
            />
          </div>
        )}

        {isError && (
          <div className="mt-4 p-5 bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900 rounded-2xl space-y-4 max-w-3xl">
            <div className="flex items-start gap-3">
              <div className="p-2.5 bg-rose-100 dark:bg-rose-900/60 rounded-xl text-rose-600 dark:text-rose-400 shrink-0">
                <span className="text-xl">🚨</span>
              </div>
              <div className="flex-1 min-w-0">
                <h3 className="font-bold text-sm text-rose-900 dark:text-rose-200">
                  Execution Halted / Pipeline Error
                </h3>
                <p className="text-xs text-rose-700 dark:text-rose-300 mt-1 font-mono break-all bg-white dark:bg-slate-900/80 p-3 rounded-lg border border-rose-200 dark:border-rose-900/60 leading-relaxed">
                  {taskData?.error_message || "An unexpected error occurred during execution."}
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-3 pt-1">
              <input
                type="file"
                ref={videoInputRef}
                onChange={handleAttachVideo}
                accept="video/*"
                className="hidden"
              />

              <button
                disabled={isRetrying}
                onClick={() => handleRetry(false)}
                className="bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 text-white font-bold text-xs px-4 py-2.5 rounded-xl transition-all flex items-center gap-2 shadow-xs cursor-pointer"
              >
                {isRetrying ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <RotateCcw className="w-3.5 h-3.5" />
                )}
                <span>🔄 Re-crawl & Retry Investigation</span>
              </button>

              <button
                disabled={isAttachingVideo}
                onClick={() => videoInputRef.current?.click()}
                className="bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold text-xs px-4 py-2.5 rounded-xl transition-all flex items-center gap-2 shadow-xs cursor-pointer"
              >
                {isAttachingVideo ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <UploadCloud className="w-3.5 h-3.5" />
                )}
                <span>📁 Attach / Upload Video File</span>
              </button>

              <button
                disabled={isRetrying}
                onClick={() => handleRetry(true)}
                className="bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white font-bold text-xs px-4 py-2.5 rounded-xl transition-all flex items-center gap-2 shadow-xs cursor-pointer"
              >
                <Zap className="w-3.5 h-3.5" />
                <span>Force Re-download</span>
              </button>

              <button
                onClick={() => router.push("/?view=crawler")}
                className="bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 font-bold text-xs px-4 py-2.5 rounded-xl transition-colors cursor-pointer flex items-center gap-1.5"
              >
                <Globe className="w-3.5 h-3.5 text-blue-500" />
                <span>Web Investigator (Cookies)</span>
              </button>

              <button
                disabled={isDeleting}
                onClick={handleDeleteTask}
                className="bg-rose-700 hover:bg-rose-800 disabled:opacity-50 text-white font-bold text-xs px-4 py-2.5 rounded-xl transition-all flex items-center gap-2 shadow-xs cursor-pointer ml-auto"
                title="Permanently delete this case and files"
              >
                {isDeleting ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <Trash2 className="w-3.5 h-3.5" />
                )}
                <span>🗑️ Delete Case</span>
              </button>
            </div>

            {taskData?.error_message?.toLowerCase().includes("age") && (
              <div className="bg-amber-50/80 dark:bg-amber-950/40 border border-amber-200/80 dark:border-amber-900 rounded-xl p-3.5 text-xs text-amber-900 dark:text-amber-200 space-y-2">
                <div className="font-bold flex items-center gap-1.5 text-amber-950 dark:text-amber-100">
                  <span>💡</span> Why this happened & 3 ways to fix it:
                </div>
                <p className="text-[11px] text-amber-800 dark:text-amber-300 leading-relaxed">
                  YouTube marked this video as age-restricted (18+), requiring authenticated account verification to download.
                </p>
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1 text-[11px]">
                  <div className="p-2.5 bg-white/70 dark:bg-slate-900/60 rounded-lg border border-amber-200/60 dark:border-amber-900/60">
                    <div className="font-bold text-emerald-700 dark:text-emerald-400 mb-1">1. Click "Re-crawl & Retry"</div>
                    <p className="text-slate-600 dark:text-slate-400">If the video was downloaded in any previous task, it will be automatically recovered and processed instantly.</p>
                  </div>
                  <div className="p-2.5 bg-white/70 dark:bg-slate-900/60 rounded-lg border border-amber-200/60 dark:border-amber-900/60">
                    <div className="font-bold text-indigo-700 dark:text-indigo-400 mb-1">2. Attach Video File</div>
                    <p className="text-slate-600 dark:text-slate-400">If you downloaded the video (via Y2mate, ssYouTube, or locally), click <strong>"Attach / Upload Video File"</strong> above.</p>
                  </div>
                  <div className="p-2.5 bg-white/70 dark:bg-slate-900/60 rounded-lg border border-amber-200/60 dark:border-amber-900/60">
                    <div className="font-bold text-amber-700 dark:text-amber-400 mb-1">3. Export Cookies</div>
                    <p className="text-slate-600 dark:text-slate-400">In Brave/Chrome, click the <em>Get cookies.txt LOCALLY</em> extension, copy cookies, and paste in Web Investigator.</p>
                  </div>
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      {!isProcessing && (metrics || taskData) && (
        <Tabs value={currentTab} onValueChange={handleTabChange} className="w-full">
          <TabsList className="w-full flex justify-start bg-transparent border-b border-slate-200 dark:border-slate-800 p-0 h-10 mb-6 overflow-x-auto gap-4">
            <TabsTrigger value="overview" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Overview
            </TabsTrigger>
            <TabsTrigger value="explorer" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Segment Explorer
            </TabsTrigger>
            <TabsTrigger value="reports" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Reports
            </TabsTrigger>
            <TabsTrigger value="court_report" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <FileText className="w-3.5 h-3.5" />
              Assessment Report (DOCX)
            </TabsTrigger>
            <TabsTrigger value="similarity" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Similar Sites
            </TabsTrigger>
            <TabsTrigger value="security" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Security Checks
            </TabsTrigger>
            <TabsTrigger value="endpoints" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              API Capture
            </TabsTrigger>
            <TabsTrigger value="osint" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Globe className="w-3.5 h-3.5" />
              OSINT & Social
            </TabsTrigger>
            <TabsTrigger value="apks" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Smartphone className="w-3.5 h-3.5" />
              APK Analysis
            </TabsTrigger>
            <TabsTrigger value="banking_intel" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Landmark className="w-3.5 h-3.5" />
              Banking & Payment Intel
            </TabsTrigger>
            <TabsTrigger value="ocr_search" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Search className="w-3.5 h-3.5" />
              OCR Transcript Search
            </TabsTrigger>
            <TabsTrigger value="affiliate_radar" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Users className="w-3.5 h-3.5" />
              Userbase
            </TabsTrigger>
            <TabsTrigger value="mirror_radar" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Radar className="w-3.5 h-3.5" />
              Mirror Radar
            </TabsTrigger>
            <TabsTrigger value="workflow_diagram" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Workflow className="w-3.5 h-3.5" />
              Workflow Diagram
            </TabsTrigger>
            <TabsTrigger value="timing" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-600 dark:data-[state=active]:text-blue-400 data-[state=active]:font-semibold data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Clock className="w-3.5 h-3.5" />
              Execution Timing
            </TabsTrigger>
          </TabsList>

          <TabsContent value="overview">
            {metrics ? (
              <OverviewTab metrics={metrics} summaryData={summaryData} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-700 dark:text-slate-300 font-bold mb-1">No Video Segments Available</p>
                <p className="text-xs text-slate-500">Video analysis metrics are not present for this task. You can still inspect OSINT & Social, APK Analysis, Security Checks, API Capture, Banking & Payment Intel, and OCR transcript search using the tabs above.</p>
              </div>
            )}
          </TabsContent>
          <TabsContent value="explorer">
            {metrics ? (
              <SegmentExplorerTab metrics={metrics} summaryData={summaryData} taskId={taskId} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-500 text-xs">No video segment explorer data available for this task.</p>
              </div>
            )}
          </TabsContent>
          <TabsContent value="reports">
            <ReportsTab summaryData={summaryData} taskId={taskId} />
          </TabsContent>
          <TabsContent value="court_report">
            <DocxReportTab taskId={taskId} summaryData={summaryData} />
          </TabsContent>
          <TabsContent value="similarity">
            <SimilarityTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="security">
            <SecurityTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="endpoints">
            <ApiCaptureTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="osint">
            <OsintTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="apks">
            <ApkTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="banking_intel">
            <BankingIntelligenceTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="ocr_search">
            <OcrSearchTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="affiliate_radar">
            <AffiliateRadarTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="mirror_radar">
            <MirrorRadarTab taskId={taskId} />
          </TabsContent>
          <TabsContent value="workflow_diagram">
            <WorkflowDiagramTab taskId={taskId} summaryData={summaryData} />
          </TabsContent>
          <TabsContent value="timing">
            <TimingMetricsTab
              activeTaskId={taskId || ""}
              onSelectTaskId={(newId) => {
                const params = new URLSearchParams(searchParams.toString());
                params.set("task", newId);
                params.set("tab", "timing");
                router.push(`/?${params.toString()}`);
              }}
            />
          </TabsContent>
        </Tabs>
      )}

      {!isProcessing && !taskData && !isLoading && (
        <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl">
          <p className="text-slate-500 text-sm font-medium">No analysis data or task found.</p>
        </div>
      )}
    </div>
  );
}
