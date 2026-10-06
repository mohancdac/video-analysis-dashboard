"use client";

import { useEffect, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import axios from "axios";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Loader2, Video, BarChart2, Clock, Target, CreditCard, Search, FileText, Sun, Moon } from "lucide-react";

import { formatDurationMinSec } from "@/lib/utils";
import { useDashboardMetrics } from "@/hooks/useDashboardMetrics";
import { OverviewTab } from "./tabs/OverviewTab";
import { TimelineTab } from "./tabs/TimelineTab";
import { BettingTab } from "./tabs/BettingTab";
import { TransactionsTab } from "./tabs/TransactionsTab";
import { SegmentExplorerTab } from "./tabs/SegmentExplorerTab";
import { ReportsTab } from "./tabs/ReportsTab";
import { SimilarityTab } from "./tabs/SimilarityTab";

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
          </div>
          {!isProcessing && (
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleTabChange("reports")}
                className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              >
                <FileText className="w-3.5 h-3.5" /> Jump to Forensic Report
              </button>
            </div>
          )}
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
              <div className="flex justify-between text-xs font-bold text-slate-500 uppercase">
                <span>Pipeline Progress: {taskData?.current_phase || "Processing"}</span>
                <span>{Math.round((taskData.progress || 0) * 100)}%</span>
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
      </div>

      {!isProcessing && metrics && (
        <Tabs value={currentTab} onValueChange={handleTabChange} className="w-full">
          <TabsList className="w-full flex justify-start bg-transparent border-b border-slate-200 p-0 h-10 mb-6 overflow-x-auto gap-4">
            <TabsTrigger value="overview" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Overview
            </TabsTrigger>
            <TabsTrigger value="timeline" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Timeline
            </TabsTrigger>
            <TabsTrigger value="betting" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Betting Analysis
            </TabsTrigger>
            <TabsTrigger value="transactions" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Transactions
            </TabsTrigger>
            <TabsTrigger value="explorer" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Segment Explorer
            </TabsTrigger>
            <TabsTrigger value="reports" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Reports
            </TabsTrigger>
            <TabsTrigger value="similarity" className="data-[state=active]:bg-transparent data-[state=active]:border-slate-800 data-[state=active]:text-slate-900 data-[state=active]:shadow-none border-b-2 border-transparent rounded-none h-full px-1 flex items-center gap-2 font-medium text-slate-500 hover:text-slate-700">
              Similar Sites
            </TabsTrigger>
          </TabsList>

          <TabsContent value="overview">
            <OverviewTab metrics={metrics} summaryData={summaryData} />
          </TabsContent>
          <TabsContent value="timeline">
            <TimelineTab metrics={metrics} summaryData={summaryData} />
          </TabsContent>
          <TabsContent value="betting">
            <BettingTab metrics={metrics} />
          </TabsContent>
          <TabsContent value="transactions">
            <TransactionsTab metrics={metrics} />
          </TabsContent>
          <TabsContent value="explorer">
            <SegmentExplorerTab metrics={metrics} summaryData={summaryData} taskId={taskId} />
          </TabsContent>
          <TabsContent value="reports">
            <ReportsTab summaryData={summaryData} taskId={taskId} />
          </TabsContent>
          <TabsContent value="similarity">
            <SimilarityTab taskId={taskId} />
          </TabsContent>
        </Tabs>
      )}
    </div>
  );
}
