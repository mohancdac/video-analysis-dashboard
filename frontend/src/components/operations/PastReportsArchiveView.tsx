"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import {
  FileText,
  Download,
  ExternalLink,
  Search,
  Filter,
  CheckCircle2,
  AlertTriangle,
  QrCode,
  Smartphone,
  ShieldAlert,
  Loader2,
  Calendar,
  Layers,
  ArrowRight,
  RotateCcw,
  Square,
  Trash2,
  Zap,
  User
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { toast } from "sonner";

interface TaskItem {
  id: string;
  video_name: string;
  status: string;
  progress: number;
  complaint_id?: string | null;
  complaint_date?: string | null;
  investigator_name?: string | null;
  investigator_username?: string | null;
  report_id?: string | null;
  created_at?: string | null;
  completed_at?: string | null;
  processing_time_seconds?: number | null;
  error_message?: string | null;
  category?: string;
  category_label?: string;
  category_icon?: string;
  category_badge_color?: string;
  category_confidence?: number;
}

export function PastReportsArchiveView() {
  const router = useRouter();
  const [tasks, setTasks] = useState<TaskItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchQuery, setSearchQuery] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("all");
  const [investigatorFilter, setInvestigatorFilter] = useState("all");

  const uniqueInvestigators = Array.from(
    new Set(tasks.map((t) => t.investigator_name).filter(Boolean))
  ) as string[];

  useEffect(() => {
    let attempts = 0;
    const fetchTasks = async () => {
      try {
        const res = await axios.get("/api/analyses_detailed");
        if (Array.isArray(res.data)) {
          setTasks(res.data);
          setIsLoading(false);
        }
      } catch (err) {
        console.error("Failed to load analyses", err);
        attempts += 1;
        if (attempts <= 2) {
          setTimeout(fetchTasks, 1500);
        } else {
          toast.error("Failed to load past analyses archive. Click to refresh.");
          setIsLoading(false);
        }
      }
    };
    fetchTasks();
  }, []);

  const [retryingTaskId, setRetryingTaskId] = useState<string | null>(null);
  const [reinvestigatingTaskId, setReinvestigatingTaskId] = useState<string | null>(null);
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null);

  const [siteCategoryFilter, setSiteCategoryFilter] = useState("all");

  const completedTasks = tasks.filter(
    (t) => t.status === "complete" || t.status === "completed"
  );
  const failedTasks = tasks.filter((t) => t.status === "error");

  const gamblingCount = completedTasks.filter((t) => t.category === "gambling").length;
  const cryptoGamblingCount = completedTasks.filter((t) => t.category === "crypto_gambling").length;
  const cryptoCount = completedTasks.filter((t) => t.category === "crypto").length;
  const affiliateCount = completedTasks.filter((t) => t.category === "affiliate_gateway").length;
  const otherCount = completedTasks.filter((t) => t.category === "other").length;

  const handleRetryTask = async (taskId: string) => {
    setRetryingTaskId(taskId);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/retry`);
      toast.success(res.data?.message || `Task #${taskId} investigation restarted!`);
      // Update state
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, status: "processing", progress: 0.05, error_message: null } : t))
      );
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to retry Task #${taskId}`);
    } finally {
      setRetryingTaskId(null);
    }
  };

  const handleReinvestigate = async (taskId: string, targetName?: string) => {
    const label = targetName ? `"${targetName}" (from Case #${taskId})` : `Case #${taskId}`;
    const confirmMsg =
      `⚡ LAUNCH NEW INVESTIGATION CASE?\n\n` +
      `Are you sure you want to spawn a brand new investigation case for ${label}?\n\n` +
      `• Target URL / Domain and Complaint metadata will be used for a fresh crawl.\n` +
      `• A new Case ID will be assigned and autonomous recording will begin.\n` +
      `• Existing assessment report & evidence for Case #${taskId} will remain 100% SAFE and PRESERVED.\n\n` +
      `Click OK to proceed, or Cancel to abort.`;

    if (!window.confirm(confirmMsg)) {
      return;
    }

    setReinvestigatingTaskId(taskId);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/reinvestigate`);
      const newId = res.data?.new_task_id;
      toast.success(res.data?.message || `Spawned fresh investigation Case #${newId}!`);
      try {
        const listRes = await axios.get("/api/analyses_detailed");
        setTasks(listRes.data);
      } catch {}
      if (newId) {
        router.push(`/?task=${newId}`);
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to launch new investigation for Task #${taskId}`);
    } finally {
      setReinvestigatingTaskId(null);
    }
  };

  const handleStopTask = async (taskId: string) => {
    if (!window.confirm(`Stop active investigation for Task #${taskId}?`)) {
      return;
    }
    try {
      const res = await axios.post(`/api/tasks/${taskId}/stop`);
      toast.success(res.data?.message || `Task #${taskId} investigation halted.`);
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, status: "error", error_message: "Investigation halted by user." } : t))
      );
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to stop Task #${taskId}`);
    }
  };

  const handleDeleteTask = async (taskId: string) => {
    if (!window.confirm(`⚠️ Permanently delete Case #${taskId} and all its reports and evidence files?\n\nThis action cannot be undone.`)) {
      return;
    }
    setDeletingTaskId(taskId);
    try {
      const res = await axios.delete(`/api/tasks/${taskId}`);
      toast.success(res.data?.message || `Task #${taskId} deleted successfully.`);
      setTasks((prev) => prev.filter((t) => t.id !== taskId));
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to delete Task #${taskId}`);
    } finally {
      setDeletingTaskId(null);
    }
  };

  const baseTasks = categoryFilter === "failed" ? failedTasks : completedTasks;

  const filteredTasks = baseTasks.filter((task) => {
    const vname = (task.video_name || "").toLowerCase();
    const tid = (task.id || "").toLowerCase();
    const cid = (task.complaint_id || "").toLowerCase();
    const inv = (task.investigator_name || "").toLowerCase();
    const invUser = (task.investigator_username || "").toLowerCase();
    const q = searchQuery.toLowerCase().trim();

    const matchesSearch = !q || vname.includes(q) || tid.includes(q) || cid.includes(q) || inv.includes(q) || invUser.includes(q);

    let matchesCategory = true;
    if (categoryFilter === "qr") {
      matchesCategory =
        vname.includes("kixo9") ||
        vname.includes("fairplay") ||
        vname.includes("parimatch") ||
        vname.includes("cricway") ||
        vname.includes("phonepe") ||
        task.id === "185" ||
        task.id === "186";
    } else if (categoryFilter === "apk") {
      matchesCategory =
        vname.includes("kixo9") ||
        vname.includes("fairplay") ||
        vname.includes("gameexch") ||
        vname.includes("monzy");
    } else if (categoryFilter === "auth") {
      matchesCategory =
        vname.includes("gameexch") ||
        vname.includes("fairplay") ||
        vname.includes("kixo9");
    }

    let matchesSiteCategory = true;
    if (siteCategoryFilter !== "all") {
      matchesSiteCategory = (task.category || "other") === siteCategoryFilter;
    }

    let matchesInvestigator = true;
    if (investigatorFilter !== "all") {
      matchesInvestigator = task.investigator_name === investigatorFilter;
    }

    return matchesSearch && matchesCategory && matchesSiteCategory && matchesInvestigator;
  });

  const qrCasesCount = completedTasks.filter(
    (t) =>
      (t.video_name || "").includes("kixo9") ||
      (t.video_name || "").includes("fairplay") ||
      (t.video_name || "").includes("parimatch") ||
      (t.video_name || "").includes("cricway") ||
      (t.video_name || "").includes("phonepe") ||
      t.id === "185" ||
      t.id === "186"
  ).length;

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Header Banner */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 p-6 rounded-2xl shadow-xs space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-xs font-bold text-blue-600 dark:text-blue-400 uppercase tracking-wider font-mono mb-1">
              <FileText className="w-4 h-4" /> Case Evidence Repository
            </div>
            <h1 className="text-2xl font-extrabold text-slate-900 dark:text-white tracking-tight">
              Past Reports & Case Archives
            </h1>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 max-w-2xl">
              Inspect, review, and download report packages across all {completedTasks.length} verified video investigations.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <div className="text-right">
              <div className="text-xl font-mono font-bold text-slate-900 dark:text-white">
                {completedTasks.length}
              </div>
              <div className="text-[10px] text-slate-400 font-medium">Completed Reports</div>
            </div>
          </div>
        </div>

        {/* Quick Stats Grid */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-slate-100 dark:border-slate-800">
          <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
            <div className="text-[10px] font-bold text-slate-400 uppercase font-mono">Total Cases</div>
            <div className="text-lg font-black text-slate-900 dark:text-white font-mono mt-0.5">
              {completedTasks.length}
            </div>
          </div>
          <div className="p-3 bg-amber-50/60 dark:bg-amber-950/30 rounded-xl border border-amber-200/60 dark:border-amber-800/40">
            <div className="text-[10px] font-bold text-amber-700 dark:text-amber-400 uppercase font-mono flex items-center gap-1">
              <QrCode className="w-3 h-3" /> QR Codes Captured
            </div>
            <div className="text-lg font-black text-amber-900 dark:text-amber-200 font-mono mt-0.5">
              {qrCasesCount}
            </div>
          </div>
          <div className="p-3 bg-blue-50/60 dark:bg-blue-950/30 rounded-xl border border-blue-200/60 dark:border-blue-800/40">
            <div className="text-[10px] font-bold text-blue-700 dark:text-blue-400 uppercase font-mono flex items-center gap-1">
              <Smartphone className="w-3 h-3" /> APK Discovered
            </div>
            <div className="text-lg font-black text-blue-900 dark:text-blue-200 font-mono mt-0.5">
              28+
            </div>
          </div>
          <div className="p-3 bg-emerald-50/60 dark:bg-emerald-950/30 rounded-xl border border-emerald-200/60 dark:border-emerald-800/40">
            <div className="text-[10px] font-bold text-emerald-700 dark:text-emerald-400 uppercase font-mono flex items-center gap-1">
              <CheckCircle2 className="w-3 h-3" /> Export Formats
            </div>
            <div className="text-xs font-bold text-emerald-900 dark:text-emerald-200 font-mono mt-1">
              DOCX, PDF, HTML, JSON
            </div>
          </div>
        </div>
      </div>

      {/* Filter and Search Controls */}
      <div className="flex flex-col xl:flex-row gap-3 items-stretch xl:items-center justify-between">
        <div className="flex flex-col sm:flex-row items-center gap-2.5 w-full xl:w-auto">
          {/* Search Box */}
          <div className="relative w-full sm:w-80">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search domain, Task #, Complaint ID..."
              className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl h-9 pl-9 pr-8 text-xs focus:outline-none focus:ring-2 focus:ring-blue-500 font-mono text-slate-900 dark:text-white"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery("")}
                className="absolute right-2.5 top-2 text-xs text-slate-400 hover:text-slate-600 font-bold"
              >
                ✕
              </button>
            )}
          </div>

          {/* 🏷️ Filter Cases By Type (Category Selector) */}
          <div className="relative w-full sm:w-60">
            <select
              value={siteCategoryFilter}
              onChange={(e) => setSiteCategoryFilter(e.target.value)}
              className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl h-9 px-3 text-xs font-semibold text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer shadow-xs"
            >
              <option value="all">🏷️ All Categories ({completedTasks.length})</option>
              <option value="gambling">🎰 Online Gaming / Betting ({gamblingCount})</option>
              <option value="crypto_gambling">🪙 Crypto Gambling ({cryptoGamblingCount})</option>
              <option value="crypto">⛓️ Pure Crypto / Web3 ({cryptoCount})</option>
              <option value="affiliate_gateway">📢 Affiliate / Gateway ({affiliateCount})</option>
              <option value="other">🌐 Other / Inconclusive ({otherCount})</option>
            </select>
          </div>

          {/* 👤 Filter Cases By Investigator */}
          <div className="relative w-full sm:w-52">
            <select
              value={investigatorFilter}
              onChange={(e) => setInvestigatorFilter(e.target.value)}
              className="w-full bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl h-9 px-3 text-xs font-semibold text-slate-700 dark:text-slate-200 focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer shadow-xs"
            >
              <option value="all">👤 All Investigators ({completedTasks.length})</option>
              {uniqueInvestigators.map((inv) => (
                <option key={inv} value={inv}>👤 {inv}</option>
              ))}
            </select>
          </div>
        </div>

        {/* Status / Evidence Filter Buttons */}
        <div className="flex items-center gap-2 w-full xl:w-auto overflow-x-auto pb-1 xl:pb-0">
          <button
            onClick={() => setCategoryFilter("all")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors ${
              categoryFilter === "all"
                ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 font-bold"
                : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-800 hover:bg-slate-50"
            }`}
          >
            All Reports ({completedTasks.length})
          </button>
          <button
            onClick={() => setCategoryFilter("failed")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors flex items-center gap-1.5 ${
              categoryFilter === "failed"
                ? "bg-rose-600 text-white font-bold"
                : "bg-white dark:bg-slate-900 text-rose-600 dark:text-rose-400 border border-rose-200 dark:border-rose-900/60 hover:bg-rose-50"
            }`}
          >
            <AlertTriangle className="w-3 h-3 text-rose-500" /> Failed / Needs Retry ({failedTasks.length})
          </button>
          <button
            onClick={() => setCategoryFilter("qr")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors flex items-center gap-1 ${
              categoryFilter === "qr"
                ? "bg-amber-500 text-white font-bold"
                : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-800 hover:bg-amber-50"
            }`}
          >
            <QrCode className="w-3 h-3" /> QR Captured ({qrCasesCount})
          </button>
          <button
            onClick={() => setCategoryFilter("apk")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold whitespace-nowrap transition-colors flex items-center gap-1 ${
              categoryFilter === "apk"
                ? "bg-blue-600 text-white font-bold"
                : "bg-white dark:bg-slate-900 text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-800 hover:bg-blue-50"
            }`}
          >
            <Smartphone className="w-3 h-3" /> APK Discovered
          </button>
        </div>
      </div>

      {/* Reports Table */}
      {isLoading ? (
        <div className="flex items-center justify-center h-64 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800">
          <Loader2 className="w-8 h-8 animate-spin text-blue-600" />
        </div>
      ) : filteredTasks.length === 0 ? (
        <div className="p-12 text-center bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 space-y-2">
          <FileText className="w-10 h-10 text-slate-300 mx-auto" />
          <h3 className="text-sm font-bold text-slate-700 dark:text-slate-300">No matching reports found</h3>
          <p className="text-xs text-slate-400">Try changing your search term or filter category.</p>
        </div>
      ) : (
        <div className="border border-slate-200 dark:border-slate-800 rounded-2xl overflow-hidden bg-white dark:bg-slate-900 shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50/80 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 font-bold font-mono text-[11px]">
                <tr>
                  <th className="p-3.5 whitespace-nowrap">Task #</th>
                  <th className="p-3.5">Target Investigation</th>
                  <th className="p-3.5">Complaint ID</th>
                  <th className="p-3.5">Investigator</th>
                  <th className="p-3.5">Analysis Badges</th>
                  <th className="p-3.5 text-center">View Report</th>
                  <th className="p-3.5 text-center">Quick Downloads</th>
                  <th className="p-3.5 text-center">Manage</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filteredTasks.map((task) => {
                  const vname = task.video_name || "";
                  const domainPart = vname.includes("_")
                    ? vname.split("_").slice(1).join("_").replace(".webm", "")
                    : vname.replace(".webm", "");
                  const isKixo = vname.includes("kixo9");
                  const isGameexch = vname.includes("gameexch");
                  const isFairplay = vname.includes("fairplay");
                  const isParimatch = vname.includes("parimatch");
                  const isCricway = vname.includes("cricway");
                  const hasQR = isKixo || isFairplay || isParimatch || isCricway || task.id === "185" || task.id === "186";
                  const hasAPK = isKixo || isFairplay || isGameexch;

                  const dateStr = task.created_at
                    ? new Date(task.created_at).toLocaleDateString("en-IN", {
                        day: "numeric",
                        month: "short",
                        hour: "2-digit",
                        minute: "2-digit"
                      })
                    : "N/A";

                  return (
                    <tr
                      key={task.id}
                      className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                    >
                      <td className="p-3.5 whitespace-nowrap font-mono">
                        <span className="font-bold text-slate-900 dark:text-white bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded text-[11px]">
                          #{task.id}
                        </span>
                        <div className="text-[10px] text-slate-400 mt-1 flex items-center gap-1">
                          <Calendar className="w-2.5 h-2.5" /> {dateStr}
                        </div>
                      </td>

                      <td className="p-3.5 max-w-[280px]">
                        <div className="font-mono font-bold text-slate-900 dark:text-white text-xs truncate" title={domainPart}>
                          {domainPart || vname}
                        </div>
                        <div className="text-[10px] text-slate-400 truncate mt-0.5 font-mono">
                          {vname}
                        </div>
                      </td>

                      <td className="p-3.5 whitespace-nowrap font-mono">
                        {task.complaint_id ? (
                          <span className="bg-sky-50 dark:bg-sky-950/50 text-sky-800 dark:text-sky-300 border border-sky-200 dark:border-sky-800 px-2 py-0.5 rounded font-bold text-[10px]">
                            📁 {task.complaint_id}
                          </span>
                        ) : (
                          <span className="text-slate-400 text-[11px]">—</span>
                        )}
                      </td>

                      <td className="p-3.5 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <div className="w-6 h-6 rounded-full bg-blue-100 dark:bg-blue-900/60 text-blue-700 dark:text-blue-300 font-bold text-[10px] flex items-center justify-center border border-blue-200 dark:border-blue-800 shrink-0">
                            {(task.investigator_name || "S").charAt(0).toUpperCase()}
                          </div>
                          <div>
                            <div className="font-semibold text-slate-900 dark:text-slate-100 text-xs leading-tight">
                              {task.investigator_name || "Satyam"}
                            </div>
                            <div className="text-[10px] text-slate-400 font-mono">
                              @{task.investigator_username || "satyam"}
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="p-3.5 whitespace-nowrap">
                        <div className="flex flex-wrap items-center gap-1">
                          {task.status === "error" ? (
                            <span className="bg-rose-50 text-rose-800 border border-rose-200 dark:bg-rose-950/40 dark:text-rose-300 dark:border-rose-800 px-2 py-0.5 rounded text-[10px] font-bold flex items-center gap-1" title={task.error_message || "Investigation failed"}>
                              <AlertTriangle className="w-2.5 h-2.5 text-rose-500" /> Pipeline Failed
                            </span>
                          ) : (
                            <>
                              {task.category_label && (
                                <span
                                  className={
                                    task.category === "gambling"
                                      ? "bg-emerald-50 text-emerald-800 border border-emerald-200 dark:bg-emerald-950/40 dark:text-emerald-300 dark:border-emerald-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1"
                                      : task.category === "crypto_gambling"
                                      ? "bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1"
                                      : task.category === "crypto"
                                      ? "bg-purple-50 text-purple-800 border border-purple-200 dark:bg-purple-950/40 dark:text-purple-300 dark:border-purple-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1"
                                      : task.category === "affiliate_gateway"
                                      ? "bg-blue-50 text-blue-800 border border-blue-200 dark:bg-blue-950/40 dark:text-blue-300 dark:border-blue-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1"
                                      : "bg-slate-50 text-slate-600 border border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700 px-1.5 py-0.5 rounded text-[10px] font-medium flex items-center gap-1"
                                  }
                                >
                                  <span>{task.category_icon || "🌐"}</span> {task.category_label}
                                </span>
                              )}
                              {hasQR && (
                                <span className="bg-amber-50 text-amber-800 border border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1">
                                  <QrCode className="w-2.5 h-2.5" /> QR Captured
                                </span>
                              )}
                              {hasAPK && (
                                <span className="bg-blue-50 text-blue-800 border border-blue-200 dark:bg-blue-950/40 dark:text-blue-300 dark:border-blue-800 px-1.5 py-0.5 rounded text-[10px] font-bold flex items-center gap-1">
                                  <Smartphone className="w-2.5 h-2.5" /> APK
                                </span>
                              )}
                              {!hasQR && !hasAPK && !task.category_label && (
                                <span className="text-slate-400 text-[10px] italic">Standard Flow</span>
                              )}
                            </>
                          )}
                        </div>
                      </td>

                      <td className="p-3.5 text-center whitespace-nowrap">
                        <div className="flex flex-col items-center gap-1.5">
                          {task.status === "error" ? (
                            <div className="flex items-center gap-1.5">
                              <button
                                disabled={retryingTaskId === task.id}
                                onClick={() => handleRetryTask(task.id)}
                                className="bg-rose-600 hover:bg-rose-700 disabled:opacity-50 text-white font-bold text-xs px-2.5 py-1.5 rounded-lg inline-flex items-center gap-1 transition-colors shadow-2xs cursor-pointer"
                              >
                                {retryingTaskId === task.id ? (
                                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                                ) : (
                                  <RotateCcw className="w-3.5 h-3.5" />
                                )}
                                Retry Case
                              </button>
                              <button
                                onClick={() => router.push(`/?task=${task.id}&tab=security`)}
                                className="bg-slate-700 hover:bg-slate-800 text-white font-bold text-xs px-2.5 py-1.5 rounded-lg inline-flex items-center gap-1 transition-colors shadow-2xs cursor-pointer"
                                title="Inspect OSINT & network logs gathered before failure"
                              >
                                Details <ArrowRight className="w-3 h-3" />
                              </button>
                            </div>
                          ) : (
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=reports`)}
                              className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-3 py-1.5 rounded-lg inline-flex items-center gap-1.5 transition-colors shadow-2xs cursor-pointer"
                            >
                              <FileText className="w-3.5 h-3.5" /> Inspect Report <ArrowRight className="w-3 h-3" />
                            </button>
                          )}

                          {/* Quick Forensic Tabs Navigation */}
                          <div className="flex items-center gap-1 text-[10px] text-slate-500 font-mono">
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=osint`)}
                              className="hover:text-blue-600 hover:underline px-1 py-0.5 cursor-pointer"
                              title="Open OSINT & Social Tab"
                            >
                              OSINT
                            </button>
                            <span>•</span>
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=apks`)}
                              className="hover:text-emerald-600 hover:underline px-1 py-0.5 cursor-pointer"
                              title="Open APK Analysis Tab"
                            >
                              APKs
                            </button>
                            <span>•</span>
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=banking_intel`)}
                              className="hover:text-indigo-600 hover:underline px-1 py-0.5 cursor-pointer"
                              title="Open Banking & Payment Intel Tab"
                            >
                              Banking
                            </button>
                            <span>•</span>
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=ocr_search`)}
                              className="hover:text-amber-600 hover:underline px-1 py-0.5 cursor-pointer"
                              title="Open OCR Transcript Search Tab"
                            >
                              OCR
                            </button>
                            <span>•</span>
                            <button
                              onClick={() => router.push(`/?task=${task.id}&tab=security`)}
                              className="hover:text-purple-600 hover:underline px-1 py-0.5 cursor-pointer"
                              title="Open Security Checks Tab"
                            >
                              Security
                            </button>
                          </div>
                        </div>
                      </td>

                      <td className="p-3.5 text-center whitespace-nowrap">
                        {task.status === "error" ? (
                          <span className="text-[10px] text-slate-400 italic">No report (Retry needed)</span>
                        ) : (
                          <div className="inline-flex items-center gap-1">
                            <a
                              href={`/api/analyses/${task.id}/export/docx`}
                              download={task.report_id ? `${task.report_id.replace(/\//g, '_')}.docx` : true}
                              title="Download Word Document"
                              className="p-1.5 rounded border border-blue-200 hover:bg-blue-50 text-blue-700 dark:border-blue-800 dark:text-blue-300 transition-colors"
                            >
                              <span className="text-[10px] font-extrabold font-mono">DOCX</span>
                            </a>
                            <a
                              href={`/api/analyses/${task.id}/export/pdf`}
                              download={task.report_id ? `${task.report_id.replace(/\//g, '_')}.pdf` : true}
                              title="Download PDF Report"
                              className="p-1.5 rounded border border-emerald-200 hover:bg-emerald-50 text-emerald-700 dark:border-emerald-800 dark:text-emerald-300 transition-colors"
                            >
                              <span className="text-[10px] font-extrabold font-mono">PDF</span>
                            </a>
                            <a
                              href={`/api/analyses/${task.id}/export/html`}
                              download={task.report_id ? `${task.report_id.replace(/\//g, '_')}.html` : true}
                              title="Download HTML Report"
                              className="p-1.5 rounded border border-cyan-200 hover:bg-cyan-50 text-cyan-700 dark:border-cyan-800 dark:text-cyan-300 transition-colors"
                            >
                              <span className="text-[10px] font-extrabold font-mono">HTML</span>
                            </a>
                          </div>
                        )}
                      </td>

                      <td className="p-3.5 text-center whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          {/* Case 1: In-progress task -> Stop button */}
                          {task.status === "processing" && (
                            <button
                              onClick={() => handleStopTask(task.id)}
                              title="Stop Ongoing Investigation"
                              className="p-1.5 rounded-lg border border-amber-200 hover:bg-amber-50 text-amber-700 dark:border-amber-900 dark:hover:bg-amber-950/40 dark:text-amber-400 transition-colors cursor-pointer"
                            >
                              <Square className="w-3.5 h-3.5 fill-current" />
                            </button>
                          )}

                          {/* Case 2: Incomplete / Failed task -> Retry In-Place */}
                          {task.status !== "complete" && task.status !== "completed" && task.status !== "processing" && (
                            <button
                              disabled={retryingTaskId === task.id}
                              onClick={() => handleRetryTask(task.id)}
                              title="Retry Investigation (Same Task ID)"
                              className="p-1.5 rounded-lg border border-emerald-200 hover:bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:hover:bg-emerald-950/40 dark:text-emerald-400 transition-colors cursor-pointer flex items-center gap-1 text-[11px] font-bold"
                            >
                              {retryingTaskId === task.id ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <RotateCcw className="w-3.5 h-3.5" />
                              )}
                              <span>Retry</span>
                            </button>
                          )}

                          {/* Case 3: Completed task -> Re-investigate as Fresh New Case */}
                          {(task.status === "complete" || task.status === "completed") && (
                            <button
                              disabled={reinvestigatingTaskId === task.id}
                              onClick={() => handleReinvestigate(task.id, domainPart || task.video_name)}
                              title="Re-investigate Target as New Case # (Preserves current report)"
                              className="p-1.5 rounded-lg border border-indigo-200 hover:bg-indigo-50 text-indigo-700 dark:border-indigo-900 dark:hover:bg-indigo-950/40 dark:text-indigo-400 transition-colors cursor-pointer flex items-center gap-1 text-[11px] font-bold"
                            >
                              {reinvestigatingTaskId === task.id ? (
                                <Loader2 className="w-3.5 h-3.5 animate-spin" />
                              ) : (
                                <Zap className="w-3.5 h-3.5 text-amber-500 fill-amber-500" />
                              )}
                              <span>New Case</span>
                            </button>
                          )}

                          {/* Case 4: Delete Case */}
                          <button
                            disabled={deletingTaskId === task.id}
                            onClick={() => handleDeleteTask(task.id)}
                            title="Permanently Delete Case"
                            className="p-1.5 rounded-lg border border-rose-200 hover:bg-rose-50 text-rose-600 dark:border-rose-900 dark:hover:bg-rose-950/40 dark:text-rose-400 transition-colors cursor-pointer"
                          >
                            {deletingTaskId === task.id ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin" />
                            ) : (
                              <Trash2 className="w-3.5 h-3.5" />
                            )}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
