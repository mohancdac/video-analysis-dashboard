"use client";

import { useEffect, useState, useRef } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import axios from "axios";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Loader2, Video, BarChart2, Clock, Target, CreditCard, Search, FileText, Sun, Moon, RotateCcw, UploadCloud, Square, Trash2, Zap, Globe, Smartphone, Landmark } from "lucide-react";
import { toast } from "sonner";

import { formatDurationMinSec } from "@/lib/utils";
import { useDashboardMetrics } from "@/hooks/useDashboardMetrics";
import { OverviewTab } from "./tabs/OverviewTab";
import { TimelineTab } from "./tabs/TimelineTab";
import { BettingTab } from "./tabs/BettingTab";
import { TransactionsTab } from "./tabs/TransactionsTab";
import { SegmentExplorerTab } from "./tabs/SegmentExplorerTab";
import { ReportsTab } from "./tabs/ReportsTab";
import { DocxReportTab } from "./tabs/DocxReportTab";
import { SimilarityTab } from "./tabs/SimilarityTab";
import { SecurityTab } from "./tabs/SecurityTab";
import { ApiCaptureTab } from "./tabs/ApiCaptureTab";
import { OsintTab } from "./tabs/OsintTab";
import { ApkTab } from "./tabs/ApkTab";
import { BankingIntelligenceTab } from "./tabs/BankingIntelligenceTab";
import { OcrSearchTab } from "./tabs/OcrSearchTab";

import { WebInvestigatorView } from "./operations/WebInvestigatorView";
import { ManualUploadView } from "./operations/ManualUploadView";
import { OgPratsMonitorView } from "./operations/OgPratsMonitorView";
import { PastReportsArchiveView } from "./operations/PastReportsArchiveView";
import { BenchmarkView } from "./operations/BenchmarkView";

export default function DashboardView() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const taskId = searchParams.get("task");
  const activeView = searchParams.get("view") || "crawler";
  const currentTab = searchParams.get("tab") || "overview";

  const handleTabChange = (val: string) => {
    const params = new URLSearchParams(searchParams.toString());
    params.set("tab", val);
    router.push(`/?${params.toString()}`, { scroll: false });
  };
  
  const [taskData, setTaskData] = useState<any>(null);
  const [summaryData, setSummaryData] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [isDarkMode, setIsDarkMode] = useState(false);
  const [isRetrying, setIsRetrying] = useState(false);
  const [isAttachingVideo, setIsAttachingVideo] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isReinvestigating, setIsReinvestigating] = useState(false);
  const videoInputRef = useRef<HTMLInputElement>(null);

  const handleReinvestigate = async () => {
    if (!taskId) return;
    const targetLabel = taskData?.original_filename || `Task #${taskId}`;
    const confirmMsg =
      `⚡ LAUNCH NEW INVESTIGATION CASE?\n\n` +
      `Are you sure you want to spawn a brand new investigation case for ${targetLabel} (Task #${taskId})?\n\n` +
      `• Target URL / Domain and Complaint metadata will be used for a fresh crawl.\n` +
      `• A new Case ID will be assigned and autonomous recording will begin.\n` +
      `• Existing court report & evidence for Task #${taskId} will remain 100% SAFE and PRESERVED.\n\n` +
      `Click OK to proceed, or Cancel to abort.`;

    if (!window.confirm(confirmMsg)) {
      return;
    }

    setIsReinvestigating(true);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/reinvestigate`);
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
      `⚠️ WARNING: Are you sure you want to PERMANENTLY DELETE Task #${taskId} and all its forensic evidence, video files, and reports?\n\nThis action cannot be undone.`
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

  // Top Section Switcher Component (Streamlit radio matching style)
  const TopSectionSwitcher = () => (
    <div className="flex flex-wrap items-center justify-between gap-4 pb-4 border-b border-slate-200 mb-6">
      <div className="flex items-center gap-2 bg-slate-100 p-1 rounded-xl">
        <button
          onClick={() => router.push("/?view=crawler")}
          className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
            !taskId && activeView === "crawler"
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          🌐 Web Investigator
        </button>
        <button
          onClick={() => router.push("/?view=upload")}
          className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
            !taskId && activeView === "upload"
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          📂 Manual Evidence Upload
        </button>
        <button
          onClick={() => router.push("/?view=og_prats")}
          className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
            !taskId && activeView === "og_prats"
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          📡 OG-PRATS Web Monitor
        </button>
        <button
          onClick={() => router.push("/?view=reports")}
          className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
            !taskId && activeView === "reports"
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          📋 Past Reports Library
        </button>
        <button
          onClick={() => router.push("/?view=benchmark")}
          className={`px-4 py-1.5 rounded-lg text-xs font-bold transition-all ${
            !taskId && activeView === "benchmark"
              ? "bg-white text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900"
          }`}
        >
          🧪 Seed Benchmark Suite
        </button>
      </div>

      <button
        onClick={toggleDarkMode}
        className="px-4 py-1.5 rounded-lg border border-slate-200 bg-white text-slate-700 text-xs font-semibold shadow-sm hover:bg-slate-50 transition-colors flex items-center gap-2"
      >
        {isDarkMode ? <Sun size={14} /> : <Moon size={14} />}
        {isDarkMode ? "Light Mode" : "Dark Mode"}
      </button>
    </div>
  );

  // If no task is selected, render the active Operations view
  if (!taskId) {
    return (
      <div className="space-y-6 pb-20 font-sans">
        <TopSectionSwitcher />
        {activeView === "crawler" && <WebInvestigatorView />}
        {activeView === "upload" && <ManualUploadView />}
        {activeView === "og_prats" && <OgPratsMonitorView />}
        {activeView === "reports" && <PastReportsArchiveView />}
        {activeView === "benchmark" && <BenchmarkView />}
      </div>
    );
  }

  if (isLoading && !taskData) {
    return (
      <div className="space-y-6 pb-20 font-sans">
        <TopSectionSwitcher />
        <div className="flex items-center justify-center h-[50vh]">
          <Loader2 className="w-8 h-8 animate-spin text-emerald-600" />
        </div>
      </div>
    );
  }

  const isProcessing = taskData?.status === "processing";
  const isError = taskData?.status === "error";

  return (
    <div className="space-y-6 pb-20 font-sans">
      <TopSectionSwitcher />

      <div className="mb-6 bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 p-5 rounded-2xl shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <h1 className="font-extrabold text-2xl tracking-tight text-slate-900 dark:text-white flex items-center gap-2">
              <span className="text-blue-600 dark:text-blue-400">🎬</span> Video Analysis
            </h1>
            <span className="font-mono text-xs text-cyan-700 dark:text-cyan-300 bg-cyan-50 dark:bg-cyan-950/60 px-3 py-1 rounded-full border border-cyan-200 dark:border-cyan-800 font-bold">
              Task #{taskData?.id || taskId || "unknown"}
            </span>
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
                className="bg-amber-600 hover:bg-amber-700 disabled:opacity-50 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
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
                  className="bg-indigo-600 hover:bg-indigo-700 disabled:opacity-50 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
                  title="Spawn fresh investigation Case # for this target while keeping current report"
                >
                  {isReinvestigating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Zap className="w-3.5 h-3.5 text-amber-300 fill-amber-300" />}
                  <span>Re-investigate (New Case)</span>
                </button>
                <button
                  onClick={() => handleTabChange("reports")}
                  className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
                >
                  <FileText className="w-3.5 h-3.5" /> Jump to Forensic Report
                </button>
              </>
            )}

            <button
              disabled={isDeleting}
              onClick={handleDeleteTask}
              className="bg-rose-50 hover:bg-rose-100 dark:bg-rose-950/40 dark:hover:bg-rose-900/60 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-800 font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs cursor-pointer"
              title="Permanently remove case and all forensic files"
            >
              {isDeleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5 text-rose-600 dark:text-rose-400" />}
              <span>Delete Case</span>
            </button>
          </div>
        </div>

        {!isProcessing && metrics && (
          <div className="flex flex-wrap items-center gap-2 text-xs font-medium pt-1">
            <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 px-3 py-1 rounded-lg font-mono text-[11px]">
              <span className="text-slate-400">📄</span>
              <span className="font-bold">{taskData?.original_filename || summaryData?.original_filename || "Video File"}</span>
            </div>
            <div className="flex items-center gap-1 bg-slate-50 dark:bg-slate-800/60 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-lg border border-slate-200/60 dark:border-slate-700/60 text-[11px]">
              <span>📊</span> {metrics.segmentCount} {metrics.segmentCount === 1 ? "segment" : "segments"}
            </div>
            <div className="flex items-center gap-1 bg-slate-50 dark:bg-slate-800/60 text-slate-600 dark:text-slate-300 px-2.5 py-1 rounded-lg border border-slate-200/60 dark:border-slate-700/60 text-[11px]">
              <span>⏱️</span> {formatDurationMinSec(metrics.totalDuration)} duration
            </div>
            <div className={`flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] ${
              metrics.totalQrCodes > 0 
                ? "bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800" 
                : "bg-slate-50 text-slate-600 border-slate-200/60 dark:bg-slate-800/60 dark:text-slate-300 dark:border-slate-700/60"
            }`}>
              <span>📱</span> {metrics.totalQrCodes} QR {metrics.totalQrCodes === 1 ? "detection" : "detections"}
            </div>
            <div className={`flex items-center gap-1 px-2.5 py-1 rounded-lg border text-[11px] ${
              metrics.failedTxTimes.length > 0 
                ? "bg-rose-50 text-rose-800 border-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-800" 
                : "bg-slate-50 text-slate-600 border-slate-200/60 dark:bg-slate-800/60 dark:text-slate-300 dark:border-slate-700/60"
            }`}>
              <span>🚨</span> {metrics.failedTxTimes.length} failed {metrics.failedTxTimes.length === 1 ? "transaction" : "transactions"}
            </div>
          </div>
        )}

        {isProcessing && (
          <div className="mt-4 space-y-4 max-w-3xl">
            {/* Progress Bar */}
            <div className="space-y-1">
              <div className="flex justify-between items-center text-xs font-bold text-slate-500 uppercase">
                <span>Pipeline Progress: {taskData?.current_phase || "Processing"}</span>
                <div className="flex items-center gap-2">
                  <span>{Math.round((taskData.progress || 0) * 100)}%</span>
                  <button
                    disabled={isStopping}
                    onClick={handleStopTask}
                    className="text-amber-600 dark:text-amber-400 hover:text-amber-700 flex items-center gap-1 text-[11px] font-semibold lowercase px-2 py-0.5 rounded bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800 cursor-pointer"
                    title="Stop active investigation"
                  >
                    {isStopping ? <Loader2 className="w-2.5 h-2.5 animate-spin" /> : <Square className="w-2.5 h-2.5 fill-current" />}
                    <span>stop</span>
                  </button>
                </div>
              </div>
              <div className="h-2 w-full bg-slate-100 rounded-full overflow-hidden">
                <div 
                  className="h-full bg-blue-500 rounded-full transition-all duration-500 ease-out" 
                  style={{ width: `${Math.round((taskData.progress || 0) * 100)}%` }}
                />
              </div>
            </div>

            {/* Human-in-the-Loop OTP Intervention Modal */}
            {taskData?.crawler_state === "waiting_for_otp" && (
              <div className="bg-amber-50 border-2 border-amber-300 p-4 rounded-xl space-y-3">
                <div className="flex items-center gap-2 text-amber-900 font-bold text-sm">
                  <span className="text-lg">🚨</span> 2FA / SMS OTP Required to Access Financial Gateway
                </div>
                <p className="text-xs text-amber-800">
                  The automated crawler injected seed credentials on target domain. Please enter the 6-digit OTP sent to the registered mobile/email to resume processing.
                </p>
                <div className="flex gap-2">
                  <input
                    type="text"
                    id="react-otp-input"
                    placeholder="Enter 6-Digit OTP"
                    className="border border-amber-300 rounded-lg px-3 py-1.5 text-xs font-mono w-48 focus:outline-none focus:ring-2 focus:ring-amber-500 bg-white"
                  />
                  <button
                    onClick={async () => {
                      const input = (document.getElementById("react-otp-input") as HTMLInputElement)?.value;
                      if (input) {
                        try {
                          await axios.post(`/api/submit_otp/${taskId}`, { otp: input });
                          alert("✔ OTP Submitted! Resuming crawler...");
                        } catch (e: any) {
                          alert("Error submitting OTP: " + e.message);
                        }
                      }
                    }}
                    className="bg-amber-700 hover:bg-amber-800 text-white font-bold text-xs px-4 py-1.5 rounded-lg transition-colors"
                  >
                    Submit OTP & Resume Pipeline
                  </button>
                </div>
              </div>
            )}

            {/* Live Real-Time Telemetry Terminal Console */}
            <div className="bg-slate-950 border border-slate-800 rounded-xl p-4 font-['JetBrains_Mono'] text-xs shadow-inner">
              <div className="flex items-center justify-between pb-2 border-b border-slate-800 mb-3 text-slate-400">
                <span className="font-bold flex items-center gap-2 text-slate-200">
                  <span className="w-2 h-2 rounded-full bg-emerald-500 animate-ping" />
                  Live Real-Time Execution Console — Task #{taskId}
                </span>
                <span className="text-[10px] text-slate-500">Auto-streaming step-by-step logs</span>
              </div>
              <div className="space-y-1.5 max-h-60 overflow-y-auto pr-2">
                {taskData?.recent_logs && taskData.recent_logs.length > 0 ? (
                  taskData.recent_logs.map((log: any, idx: number) => {
                    const isErr = log.level === "ERROR";
                    const isWarn = log.level === "WARNING" || log.level === "WARN";
                    const colorClass = isErr ? "text-red-400 font-bold" : isWarn ? "text-amber-400" : "text-sky-300";
                    return (
                      <div key={idx} className="flex items-start gap-2 leading-relaxed">
                        <span className="text-slate-500 shrink-0 text-[10px]">{log.time}</span>
                        <span className={`shrink-0 text-[10px] font-bold ${colorClass}`}>[{log.level}]</span>
                        <span className="text-slate-200 break-all">{log.message}</span>
                      </div>
                    );
                  })
                ) : (
                  <div className="text-slate-500 italic py-2 text-center">Initializing telemetry stream...</div>
                )}
              </div>
            </div>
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
                <span>⚡</span> Force Re-download
              </button>

              <button
                onClick={() => router.push("/?view=crawler")}
                className="bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 border border-slate-200 dark:border-slate-700 font-bold text-xs px-4 py-2.5 rounded-xl transition-colors cursor-pointer flex items-center gap-1.5"
              >
                <span>🌐</span> Web Investigator (Cookies)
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
            <TabsTrigger value="overview" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Overview
            </TabsTrigger>
            <TabsTrigger value="timeline" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Timeline
            </TabsTrigger>
            <TabsTrigger value="betting" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Betting Analysis
            </TabsTrigger>
            <TabsTrigger value="transactions" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Transactions
            </TabsTrigger>
            <TabsTrigger value="explorer" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Segment Explorer
            </TabsTrigger>
            <TabsTrigger value="reports" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Reports
            </TabsTrigger>
            <TabsTrigger value="court_report" className="data-[state=active]:bg-transparent data-[state=active]:border-blue-600 dark:data-[state=active]:border-blue-400 data-[state=active]:text-blue-700 dark:data-[state=active]:text-blue-300 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <FileText className="w-3.5 h-3.5 text-blue-600" />
              Court Report (DOCX)
            </TabsTrigger>
            <TabsTrigger value="similarity" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Similar Sites
            </TabsTrigger>
            <TabsTrigger value="security" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              Security Audit
            </TabsTrigger>
            <TabsTrigger value="endpoints" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              API Capture
            </TabsTrigger>
            <TabsTrigger value="osint" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Globe className="w-3.5 h-3.5 text-blue-500" />
              OSINT & Social
            </TabsTrigger>
            <TabsTrigger value="apks" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Smartphone className="w-3.5 h-3.5 text-emerald-500" />
              APK Forensics
            </TabsTrigger>
            <TabsTrigger value="banking_intel" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Landmark className="w-3.5 h-3.5 text-indigo-500" />
              Mule Banking Intel
            </TabsTrigger>
            <TabsTrigger value="ocr_search" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 dark:data-[state=active]:border-slate-200 data-[state=active]:text-slate-900 dark:data-[state=active]:text-white data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-1.5 font-medium text-slate-500 hover:text-slate-700 dark:hover:text-slate-300 whitespace-nowrap">
              <Search className="w-3.5 h-3.5 text-amber-500" />
              OCR Transcript Search
            </TabsTrigger>
          </TabsList>

          <TabsContent value="overview">
            {metrics ? (
              <OverviewTab metrics={metrics} summaryData={summaryData} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-700 dark:text-slate-300 font-bold mb-1">No Video Segments Available</p>
                <p className="text-xs text-slate-500">Video analysis metrics are not present for this task. You can still inspect OSINT & Social, APK Forensics, Security Audit, API Capture, Banking Intel, and OCR transcript search using the forensic tabs above.</p>
              </div>
            )}
          </TabsContent>
          <TabsContent value="timeline">
            {metrics ? (
              <TimelineTab metrics={metrics} summaryData={summaryData} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-500 text-xs">No timeline data available for this task.</p>
              </div>
            )}
          </TabsContent>
          <TabsContent value="betting">
            {metrics ? (
              <BettingTab metrics={metrics} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-500 text-xs">No betting analysis data available for this task.</p>
              </div>
            )}
          </TabsContent>
          <TabsContent value="transactions">
            {metrics ? (
              <TransactionsTab metrics={metrics} />
            ) : (
              <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-6">
                <p className="text-slate-500 text-xs">No transaction funnel data available for this task.</p>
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
