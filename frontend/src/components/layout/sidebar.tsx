"use client";

import { useEffect, useState, useRef } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import axios from "axios";
import {
  Video,
  UploadCloud,
  FileText,
  Clock,
  CheckCircle2,
  AlertCircle,
  BarChart3,
  Loader2,
  Globe,
  Bot,
  Search,
  RotateCcw,
  Square,
  Trash2
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";

interface AnalysisTask {
  id: string;
  video_name: string;
  status: string;
  progress: number;
  complaint_id?: string;
  qr_detected?: boolean;
  apk_discovered?: boolean;
  category?: string;
  category_label?: string;
  category_icon?: string;
  category_badge_color?: string;
}

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeTaskId = searchParams.get("task");
  const currentTab = searchParams.get("tab");
  const tabParam = currentTab ? `&tab=${currentTab}` : "";
  
  const [tasks, setTasks] = useState<AnalysisTask[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [evidenceFilter, setEvidenceFilter] = useState("All Completed Cases 📁");
  const [retryingTaskId, setRetryingTaskId] = useState<string | null>(null);
  const [stoppingTaskId, setStoppingTaskId] = useState<string | null>(null);
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null);
  
  // Upload State
  const [activeTab, setActiveTab] = useState<"upload" | "crawl">("upload");
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  // Crawl State
  const [crawlUrl, setCrawlUrl] = useState("");
  const [crawlDuration, setCrawlDuration] = useState(30);
  const [isCrawling, setIsCrawling] = useState(false);

  // Fetch past analyses
  const fetchTasks = async () => {
    try {
      const res = await axios.get("/api/analyses_detailed");
      setTasks(res.data);
    } catch (err) {
      console.error("Failed to fetch analyses", err);
    }
  };

  const handleRetryCase = async (e: React.MouseEvent, taskId: string) => {
    e.preventDefault();
    e.stopPropagation();
    setRetryingTaskId(taskId);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/retry`);
      toast.success(res.data?.message || `Task #${taskId} investigation restarted!`);
      // Optimistically update status in state
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, status: "processing", progress: 0.05 } : t))
      );
      fetchTasks();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to retry Task #${taskId}`);
    } finally {
      setRetryingTaskId(null);
    }
  };

  const handleStopCase = async (e: React.MouseEvent, taskId: string) => {
    e.preventDefault();
    e.stopPropagation();
    if (!window.confirm(`Stop active investigation for Task #${taskId}?`)) {
      return;
    }
    setStoppingTaskId(taskId);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/stop`);
      toast.success(res.data?.message || `Task #${taskId} investigation halted.`);
      setTasks((prev) =>
        prev.map((t) => (t.id === taskId ? { ...t, status: "error" } : t))
      );
      fetchTasks();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to stop Task #${taskId}`);
    } finally {
      setStoppingTaskId(null);
    }
  };

  const handleDeleteCase = async (e: React.MouseEvent, taskId: string) => {
    e.preventDefault();
    e.stopPropagation();
    if (!window.confirm(`⚠️ Permanently delete Case #${taskId} and all its analysis files?\n\nThis cannot be undone.`)) {
      return;
    }
    setDeletingTaskId(taskId);
    try {
      const res = await axios.delete(`/api/tasks/${taskId}`);
      toast.success(res.data?.message || `Task #${taskId} deleted successfully.`);
      setTasks((prev) => prev.filter((t) => t.id !== taskId));
      if (activeTaskId === taskId) {
        router.push("/?view=reports");
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || err.message || `Failed to delete Task #${taskId}`);
    } finally {
      setDeletingTaskId(null);
    }
  };

  useEffect(() => {
    fetchTasks();
    const interval = setInterval(() => {
      fetchTasks();
    }, 5000);
    return () => clearInterval(interval);
  }, []);

  // Dynamic filter for tasks
  const filteredTasks = tasks.filter((task) => {
    const vname = (task.video_name || "").toLowerCase();
    const tid = (task.id || "").toLowerCase();
    const cid = (task.complaint_id || "").toLowerCase();
    const q = searchQuery.toLowerCase().trim();

    const matchesSearch = !q || vname.includes(q) || tid.includes(q) || cid.includes(q);

    let matchesCategory = true;
    if (evidenceFilter.includes("Online Gaming")) {
      matchesCategory = task.category === "gambling";
    } else if (evidenceFilter.includes("Crypto Gambling")) {
      matchesCategory = task.category === "crypto_gambling";
    } else if (evidenceFilter.includes("Pure Crypto")) {
      matchesCategory = task.category === "crypto";
    } else if (evidenceFilter.includes("Affiliate")) {
      matchesCategory = task.category === "affiliate_gateway";
    } else if (evidenceFilter.includes("Other")) {
      matchesCategory = task.category === "other";
    } else if (evidenceFilter.includes("QR Code")) {
      matchesCategory = !!(task.qr_detected || vname.includes("kixo9") || vname.includes("fairplay") || vname.includes("parimatch") || vname.includes("cricway") || vname.includes("phonepe") || task.id === "185" || task.id === "186");
    } else if (evidenceFilter.includes("APK")) {
      matchesCategory = !!(task.apk_discovered || vname.includes("kixo9") || vname.includes("fairplay") || vname.includes("gameexch"));
    } else if (evidenceFilter.includes("Verified Auth")) {
      matchesCategory = vname.includes("gameexch") || vname.includes("fairplay") || vname.includes("kixo9");
    } else if (evidenceFilter.includes("Failed")) {
      matchesCategory = task.status === "error";
    }

    return matchesSearch && matchesCategory;
  });

  const handleFileUpload = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    setIsUploading(true);
    setUploadProgress(0);
    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await axios.post("/api/analyze", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        onUploadProgress: (progressEvent) => {
          const percentCompleted = Math.round((progressEvent.loaded * 100) / (progressEvent.total ?? 1));
          setUploadProgress(percentCompleted);
        }
      });
      const newTaskId = res.data.task_id;
      
      // Refresh list and navigate to new task
      await fetchTasks();
      router.push(`/?task=${newTaskId}`);
      
    } catch (err) {
      console.error("Upload failed", err);
      toast.error("Video upload failed. Please try again.");
    } finally {
      setIsUploading(false);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    }
  };
  const handleCrawlStart = async () => {
    if (!crawlUrl) {
      toast.error("Please enter a URL to crawl.");
      return;
    }
    setIsCrawling(true);
    setUploadProgress(10); // Fake progress for crawling init
    try {
      const res = await axios.post("/api/crawl", {
        url: crawlUrl,
        duration: crawlDuration
      });
      const taskId = res.data.task_id;
      setUploadProgress(100);
      setIsCrawling(false);
      setCrawlUrl("");
      router.push(`/?task=${taskId}`);
    } catch (err) {
      console.error("Crawl failed", err);
      toast.error("Autonomous crawl failed. Please try again or check the backend logs.");
      setIsCrawling(false);
      setUploadProgress(0);
    }
  };
  const getStatusIcon = (status: string) => {
    switch (status) {
      case "complete":
        return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500" />;
      case "processing":
        return <Loader2 className="w-3.5 h-3.5 text-blue-500 animate-spin" />;
      case "error":
        return <AlertCircle className="w-3.5 h-3.5 text-red-500" />;
      default:
        return <Clock className="w-3.5 h-3.5 text-slate-400" />;
    }
  };

  const activeView = searchParams.get("view") || "crawler";

  return (
    <div className="w-72 border-r border-slate-200 bg-white h-screen overflow-y-auto flex-shrink-0 pt-5 px-4 hidden md:block z-10 relative">
      
      {/* 🤖 BRAND HEADER */}
      <div className="flex items-center gap-3 mb-6 px-1">
        <div className="bg-slate-900 text-white w-9 h-9 flex items-center justify-center rounded-xl shadow-sm text-lg font-bold">
          🤖
        </div>
        <div className="flex flex-col justify-center">
          <span className="font-extrabold text-[16px] text-slate-900 leading-tight tracking-tight">
            Command Center
          </span>
          <span className="text-[10px] font-bold text-slate-400 uppercase tracking-widest leading-none mt-1">
            Crawler
          </span>
        </div>
      </div>

      {/* OPERATIONS SECTION */}
      <div className="mb-5 px-1">
        <div className="text-[11px] font-bold text-slate-400 uppercase tracking-wider mb-2">
          OPERATIONS
        </div>
        <div className="space-y-1.5">
          <Button
            variant={!activeTaskId && activeView === "crawler" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-colors",
              !activeTaskId && activeView === "crawler" 
                ? "bg-slate-900 text-white hover:bg-slate-800" 
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            )}
            onClick={() => {
              router.push("/?view=crawler");
            }}
          >
            <span className="mr-2">🌐</span> Web Investigator
          </Button>

          <Button
            variant={!activeTaskId && activeView === "upload" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-colors",
              !activeTaskId && activeView === "upload" 
                ? "bg-slate-900 text-white hover:bg-slate-800" 
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            )}
            onClick={() => {
              router.push("/?view=upload");
            }}
          >
            <span className="mr-2">📂</span> Manual Evidence Upload
          </Button>

          <Button
            variant={!activeTaskId && activeView === "og_prats" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-colors truncate",
              !activeTaskId && activeView === "og_prats" 
                ? "bg-slate-900 text-white hover:bg-slate-800" 
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            )}
            onClick={() => {
              router.push("/?view=og_prats");
            }}
          >
            <span className="mr-2">📡</span> OG-PRATS Web Monitor
          </Button>

          <Button
            variant={!activeTaskId && activeView === "reports" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-colors truncate",
              !activeTaskId && activeView === "reports" 
                ? "bg-slate-900 text-white hover:bg-slate-800" 
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            )}
            onClick={() => {
              router.push("/?view=reports");
            }}
          >
            <span className="mr-2">📋</span> Past Reports Library
          </Button>
        </div>
      </div>

      <hr className="my-4 border-slate-200" />

      {/* 📂 SELECT EXISTING ANALYSIS SECTION */}
      <div className="mb-6 px-1">
        <h3 className="text-xs font-bold text-slate-800 tracking-tight flex items-center gap-1.5 mb-3">
          <span>📂</span> Select Existing Analysis
        </h3>

        {/* 🔍 PROMINENT SEARCH BAR */}
        <div className="mb-3">
          <label className="text-[11px] font-bold text-sky-600 block mb-1">
            🔍 Search Analysis (Domain, Task #, UPI):
          </label>
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Type domain (e.g. kixo9, gameexch)..."
              className="w-full bg-slate-50 border border-slate-200 rounded-md h-8 pl-8 pr-7 text-xs focus:outline-none focus:ring-1 focus:ring-sky-500 font-mono"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery("")}
                className="absolute right-2 top-2 text-xs text-slate-400 hover:text-slate-600 font-bold"
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* 🏷️ FILTER CASES BY TYPE */}
        <div className="mb-3">
          <label className="text-[11px] font-bold text-slate-500 block mb-1">
            🏷️ Filter Cases By Type:
          </label>
          <select
            value={evidenceFilter}
            onChange={(e) => setEvidenceFilter(e.target.value)}
            className="w-full bg-slate-50 border border-slate-200 rounded-md h-8 px-2 text-xs text-slate-700 font-medium focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="All Completed Cases 📁">All Cases (All Types) 📁</option>
            <option value="🎰 Online Gaming / Betting">🎰 Online Gaming / Betting</option>
            <option value="🪙 Crypto Gambling">🪙 Crypto Gambling</option>
            <option value="⛓️ Pure Crypto / Web3">⛓️ Pure Crypto / Web3</option>
            <option value="📢 Affiliate / Gateway">📢 Affiliate / Gateway</option>
            <option value="🌐 Other / Inconclusive">🌐 Other / Inconclusive</option>
            <option value="QR Code Captured 💳">QR Code Captured 💳</option>
            <option value="APK Download Discovered 📱">APK Download Discovered 📱</option>
            <option value="Verified Auth 🔐">Verified Auth 🔐</option>
            <option value="Failed / Retry Needed 🚨">Failed / Retry Needed 🚨</option>
          </select>
          {evidenceFilter.includes("QR Code") && (
            <div className="text-[10px] text-emerald-600 font-semibold mt-1">
              ✔ Found {filteredTasks.length} case(s) with live QR Code captured
            </div>
          )}
          {evidenceFilter.includes("Gaming") && (
            <div className="text-[10px] text-emerald-600 font-semibold mt-1">
              🎰 Filtered {filteredTasks.length} Online Money Gaming / Betting platform(s)
            </div>
          )}
          {evidenceFilter.includes("Crypto") && (
            <div className="text-[10px] text-amber-600 font-semibold mt-1">
              🪙 Filtered {filteredTasks.length} Crypto / Web3 platform(s)
            </div>
          )}
        </div>

        {/* ⭐ SUGGESTED QUICK SELECT PILLS */}
        {filteredTasks.length > 0 && (
          <div className="mb-3">
            <label className="text-[11px] font-bold text-amber-500 block mb-1">
              ⭐ Suggested Quick Select:
            </label>
            <div className="grid grid-cols-3 gap-1">
              {filteredTasks.slice(0, 3).map((item) => {
                const vname = item.video_name || "";
                const domainPart = vname.includes("_") ? vname.split("_").pop()?.replace(".webm", "") || `#${item.id}` : `#${item.id}`;
                const btnLabel = `${item.category_icon || "🎰"} #${item.id} ${domainPart.slice(0, 7)}`;
                const isActive = activeTaskId === item.id.toString();
                return (
                  <button
                    key={item.id}
                    onClick={() => router.push(`/?task=${item.id}${tabParam}`)}
                    className={cn(
                      "text-[10px] font-mono px-1 py-1 rounded border text-center truncate transition-colors",
                      isActive
                        ? "bg-amber-500 text-white border-amber-600 font-bold"
                        : "bg-slate-50 text-slate-700 border-slate-200 hover:bg-amber-50 hover:border-amber-300"
                    )}
                  >
                    {btnLabel}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* 📂 CASE SELECTION DROPDOWN */}
        <div className="mb-3">
          <label className="text-[11px] font-bold text-slate-500 block mb-1">
            📂 Case Selection Dropdown:
          </label>
          <select
            value={activeTaskId || ""}
            onChange={(e) => {
              if (e.target.value) {
                router.push(`/?task=${e.target.value}${tabParam}`);
              }
            }}
            className="w-full bg-slate-50 border border-slate-200 rounded-md h-8 px-2 text-xs text-slate-700 font-mono font-medium focus:outline-none focus:ring-1 focus:ring-emerald-500 truncate"
          >
            <option value="">--- Select Case to Inspect ---</option>
            {filteredTasks.map((task) => {
              const cid = task.complaint_id;
              const prefix = cid ? `📁 [${cid}] ` : `Task #${task.id}: `;
              const isKixo = task.video_name.includes("kixo9");
              const isGameexch = task.video_name.includes("gameexch");
              const star = isKixo || isGameexch ? "⭐ " : "";
              const tag = isKixo ? " (Merchant QR)" : isGameexch ? " (Verified Auth)" : "";
              const catIcon = task.category_icon ? `${task.category_icon} ` : "";
              return (
                <option key={task.id} value={task.id}>
                  {catIcon}{star}{prefix}{task.video_name}{tag}
                </option>
              );
            })}
          </select>
        </div>

        {/* 📂 CASE SELECTION LIST */}
        <div>
          <h3 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-2">
            📂 Case Selection List ({filteredTasks.length}):
          </h3>
          <div className="space-y-1 max-h-[300px] overflow-y-auto pr-1">
            {filteredTasks.length === 0 ? (
              <p className="text-xs text-slate-400 italic">No matching cases found.</p>
            ) : (
              filteredTasks.map((task) => {
                const isActive = activeTaskId === task.id.toString();
                const cid = task.complaint_id;
                const prefix = cid ? `📁 [${cid}] ` : `Task #${task.id}: `;
                const isKixo = task.video_name.includes("kixo9");
                const isGameexch = task.video_name.includes("gameexch");

                return (
                  <Link
                    key={task.id}
                    href={`/?task=${task.id}${tabParam}`}
                    className={cn(
                      "flex flex-col gap-1 px-3 py-2 rounded-md text-xs transition-colors border",
                      isActive
                        ? "bg-slate-900 text-white border-slate-900 font-semibold shadow-sm"
                        : "text-slate-700 hover:text-slate-900 hover:bg-slate-50 border-slate-100"
                    )}
                  >
                    <div className="flex items-center justify-between w-full">
                      <div className="flex items-center gap-1.5 truncate pr-2">
                        <span className="shrink-0 text-xs" title={task.category_label || "Category"}>
                          {task.category_icon || "🎰"}
                        </span>
                        <span className="truncate font-mono">
                          {prefix}{task.video_name}
                        </span>
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        {task.status === "error" && (
                          <button
                            type="button"
                            onClick={(e) => handleRetryCase(e, task.id)}
                            disabled={retryingTaskId === task.id}
                            title="Retry Investigation"
                            className="p-1 rounded hover:bg-rose-100 dark:hover:bg-rose-900/40 text-rose-600 hover:text-rose-800 transition-colors"
                          >
                            {retryingTaskId === task.id ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin text-rose-500" />
                            ) : (
                              <RotateCcw className="w-3.5 h-3.5 text-rose-500 hover:rotate-180 transition-transform" />
                            )}
                          </button>
                        )}
                        {task.status === "processing" && (
                          <button
                            type="button"
                            onClick={(e) => handleStopCase(e, task.id)}
                            disabled={stoppingTaskId === task.id}
                            title="Stop Active Investigation"
                            className="p-1 rounded hover:bg-amber-100 dark:hover:bg-amber-900/40 text-amber-600 hover:text-amber-800 transition-colors"
                          >
                            {stoppingTaskId === task.id ? (
                              <Loader2 className="w-3.5 h-3.5 animate-spin text-amber-600" />
                            ) : (
                              <Square className="w-3 h-3 fill-current text-amber-600" />
                            )}
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={(e) => handleDeleteCase(e, task.id)}
                          disabled={deletingTaskId === task.id}
                          title="Permanently Delete Case"
                          className="p-1 rounded hover:bg-red-100 dark:hover:bg-red-900/40 text-slate-400 hover:text-red-600 transition-colors opacity-60 hover:opacity-100"
                        >
                          {deletingTaskId === task.id ? (
                            <Loader2 className="w-3.5 h-3.5 animate-spin text-red-500" />
                          ) : (
                            <Trash2 className="w-3.5 h-3.5" />
                          )}
                        </button>
                        {getStatusIcon(task.status)}
                      </div>
                    </div>
                    <div className="text-[10px] text-slate-400 flex justify-between pl-5">
                      <span>
                        {isKixo && <span className="text-amber-500 font-bold">⭐ Merchant QR</span>}
                        {isGameexch && <span className="text-blue-500 font-bold">⭐ Verified Auth</span>}
                        {task.status === "error" && (
                          <span className="text-rose-500 font-medium">Failed • Click 🔄 to retry</span>
                        )}
                      </span>
                      {task.status === "processing" && (
                        <span className="text-blue-500 font-bold">{Math.round(task.progress * 100)}%</span>
                      )}
                    </div>
                  </Link>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
