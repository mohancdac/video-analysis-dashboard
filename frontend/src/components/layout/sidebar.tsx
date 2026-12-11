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
  Trash2,
  ShieldCheck,
  Radio,
  ClipboardList,
  Users,
  Folder,
  FolderSearch,
  Sparkles,
  Layers,
  ListFilter,
  Film,
  User,
  PanelLeftClose,
  PanelLeftOpen
} from "lucide-react";

import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { PaginationControls } from "@/components/ui/pagination";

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
  investigator_name?: string;
  investigator_username?: string;
}

export function Sidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const searchParams = useSearchParams();
  const { users, currentUser } = useAuth();


  const activeTaskId = searchParams.get("task");
  const currentTab = searchParams.get("tab");
  const tabParam = currentTab ? `&tab=${currentTab}` : "";

  const [tasks, setTasks] = useState<AnalysisTask[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [evidenceFilter, setEvidenceFilter] = useState("All Completed Cases");
  const [retryingTaskId, setRetryingTaskId] = useState<string | null>(null);
  const [stoppingTaskId, setStoppingTaskId] = useState<string | null>(null);
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null);
  const [sidebarPage, setSidebarPage] = useState(1);
  const SIDEBAR_PAGE_SIZE = 30;

  useEffect(() => {
    setSidebarPage(1);
  }, [searchQuery, evidenceFilter]);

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
      if (typeof document !== "undefined" && document.hidden) return;
      fetchTasks();
    }, 7500);

    const handleVisibilityChange = () => {
      if (typeof document !== "undefined" && !document.hidden) {
        fetchTasks();
      }
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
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
    if (currentUser?.name) formData.append("investigator_name", currentUser.name);
    if (currentUser?.username) formData.append("investigator_username", currentUser.username);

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
        duration: crawlDuration,
        investigator_name: currentUser?.name || "Ajay Kumar",
        investigator_username: currentUser?.username || "ajay"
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
  const [collapsed, setCollapsed] = useState(false);

  if (pathname === "/login") {
    return null;
  }

  if (collapsed) {
    return (
      <div className="w-16 border-r border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0f172a] h-full overflow-y-auto flex-shrink-0 pt-4 px-2 hidden md:flex flex-col items-center gap-3 z-10 relative transition-all duration-200">
        <button
          type="button"
          onClick={() => setCollapsed(false)}
          title="Expand Sidebar"
          className="w-9 h-9 rounded-xl bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-600 dark:text-slate-300 flex items-center justify-center transition-colors cursor-pointer"
        >
          <PanelLeftOpen className="w-4 h-4" />
        </button>
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-700 text-white flex items-center justify-center shadow-xs" title="Command Center">
          <ShieldCheck className="w-5 h-5 text-white" />
        </div>
        <hr className="w-8 border-slate-200/80 dark:border-slate-800" />
        <div className="flex flex-col gap-1.5 w-full items-center">
          <Button
            variant={!activeTaskId && activeView === "crawler" ? "default" : "outline"}
            size="icon"
            title="Web Gaming App Analysis"
            onClick={() => router.push("/?view=crawler")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "crawler" ? "bg-slate-900 text-white" : "text-blue-600 dark:text-blue-400")}
          >
            <Globe className="w-4 h-4" />
          </Button>
          <Button
            variant={!activeTaskId && activeView === "upload" ? "default" : "outline"}
            size="icon"
            title="Manual Evidence Upload"
            onClick={() => router.push("/?view=upload")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "upload" ? "bg-slate-900 text-white" : "text-amber-600 dark:text-amber-400")}
          >
            <UploadCloud className="w-4 h-4" />
          </Button>
          <Button
            variant={!activeTaskId && activeView === "og_prats" ? "default" : "outline"}
            size="icon"
            title="OG-PRATS Web Monitor"
            onClick={() => router.push("/?view=og_prats")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "og_prats" ? "bg-slate-900 text-white" : "text-cyan-600 dark:text-cyan-400")}
          >
            <Radio className="w-4 h-4" />
          </Button>
          <Button
            variant={!activeTaskId && activeView === "reports" ? "default" : "outline"}
            size="icon"
            title="Past Reports Library"
            onClick={() => router.push("/?view=reports")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "reports" ? "bg-slate-900 text-white" : "text-emerald-600 dark:text-emerald-400")}
          >
            <FileText className="w-4 h-4" />
          </Button>
          <Button
            variant={!activeTaskId && activeView === "users" ? "default" : "outline"}
            size="icon"
            title="Users & Team"
            onClick={() => router.push("/?view=users")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "users" ? "bg-slate-900 text-white" : "text-indigo-600 dark:text-indigo-400")}
          >
            <Users className="w-4 h-4" />
          </Button>
          <Button
            variant={!activeTaskId && activeView === "userbase_lookup" ? "default" : "outline"}
            size="icon"
            title="Instant Userbase Lookup"
            onClick={() => router.push("/?view=userbase_lookup")}
            className={cn("w-9 h-9 cursor-pointer", !activeTaskId && activeView === "userbase_lookup" ? "bg-slate-900 text-white" : "text-blue-600 dark:text-blue-400")}
          >
            <Globe className="w-4 h-4" />
          </Button>
        </div>
      </div>
    );
  }

  return (
    <div className="w-72 border-r border-slate-200/90 dark:border-slate-800 bg-white dark:bg-[#0f172a] h-full overflow-y-auto flex-shrink-0 pt-5 px-3.5 hidden md:block z-10 relative transition-all duration-200">

      {/* BRAND HEADER */}
      <div className="flex items-center justify-between gap-2 mb-6 px-1">
        <div className="flex items-center gap-3 min-w-0">
          <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-blue-600 to-indigo-700 text-white flex items-center justify-center shadow-xs shrink-0">
            <ShieldCheck className="w-5 h-5 text-white" />
          </div>
          <div className="flex flex-col justify-center min-w-0">
            <span className="font-extrabold text-[15px] text-slate-900 dark:text-white leading-tight tracking-tight truncate">
              Command Center
            </span>
            <span className="text-[10px] font-bold text-blue-600 dark:text-blue-400 uppercase tracking-wider leading-none mt-1 font-mono truncate">
              Web Gaming App Analysis
            </span>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setCollapsed(true)}
          title="Collapse Sidebar"
          className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer shrink-0"
        >
          <PanelLeftClose className="w-4 h-4" />
        </button>
      </div>

      {/* OPERATIONS SECTION */}
      <div className="mb-5 px-1">
        <div className="text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-2 font-mono">
          OPERATIONS
        </div>
        <div className="space-y-1.5">
          <Button
            variant={!activeTaskId && activeView === "crawler" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all cursor-pointer",
              !activeTaskId && activeView === "crawler"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=crawler");
            }}
          >
            <Globe className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "crawler" ? "text-blue-400" : "text-blue-500 dark:text-blue-400")} />
            <span className="truncate">Web Gaming App Analysis</span>
          </Button>

          <Button
            variant={!activeTaskId && activeView === "upload" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all cursor-pointer",
              !activeTaskId && activeView === "upload"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=upload");
            }}
          >
            <UploadCloud className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "upload" ? "text-amber-400" : "text-amber-500 dark:text-amber-400")} />
            <span className="truncate">Manual Evidence Upload</span>
          </Button>

          <Button
            variant={!activeTaskId && activeView === "og_prats" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all truncate cursor-pointer",
              !activeTaskId && activeView === "og_prats"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=og_prats");
            }}
          >
            <Radio className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "og_prats" ? "text-cyan-400" : "text-cyan-500 dark:text-cyan-400")} />
            <span className="truncate">OG-PRATS Web Monitor</span>
          </Button>

          <Button
            variant={!activeTaskId && activeView === "reports" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all truncate cursor-pointer",
              !activeTaskId && activeView === "reports"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=reports");
            }}
          >
            <ClipboardList className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "reports" ? "text-emerald-400" : "text-emerald-500 dark:text-emerald-400")} />
            <span className="truncate">Past Reports Library</span>
          </Button>

          <Button
            variant={!activeTaskId && activeView === "users" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all truncate cursor-pointer",
              !activeTaskId && activeView === "users"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=users");
            }}
          >
            <Users className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "users" ? "text-indigo-400" : "text-indigo-500 dark:text-indigo-400")} />
            <span className="truncate">Users &amp; Team</span>
            <span className="ml-auto text-[10px] px-1.5 py-0.5 rounded-full font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700/80">
              {users.length}
            </span>
          </Button>

          <Button
            variant={!activeTaskId && activeView === "userbase_lookup" ? "default" : "outline"}
            className={cn(
              "w-full justify-start text-xs font-semibold h-9 transition-all truncate cursor-pointer",
              !activeTaskId && activeView === "userbase_lookup"
                ? "bg-slate-900 hover:bg-slate-800 text-white font-semibold shadow-xs border-transparent dark:bg-slate-800 dark:text-white"
                : "bg-white dark:bg-slate-900/50 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-slate-100/70 dark:hover:bg-slate-800 hover:text-slate-900 dark:hover:text-white"
            )}
            onClick={() => {
              router.push("/?view=userbase_lookup");
            }}
          >
            <Globe className={cn("w-3.5 h-3.5 mr-2 shrink-0", !activeTaskId && activeView === "userbase_lookup" ? "text-blue-400" : "text-blue-500 dark:text-blue-400")} />
            <span className="truncate">Instant Userbase Lookup</span>
            <span className="ml-auto text-[10px] px-1.5 py-0.5 rounded-full font-bold bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200/80 dark:border-blue-800/80">
              Fast
            </span>
          </Button>
        </div>
      </div>

      <hr className="my-4 border-slate-200/80 dark:border-slate-800" />

      {/* SELECT EXISTING ANALYSIS SECTION */}
      <div className="mb-6 px-1">
        <h3 className="text-xs font-bold text-slate-800 dark:text-slate-200 tracking-tight flex items-center gap-1.5 mb-3 font-mono">
          <Folder className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" /> Select Existing Analysis
        </h3>

        {/* PROMINENT SEARCH BAR */}
        <div className="mb-3">
          <label className="text-[11px] font-bold text-slate-600 dark:text-slate-400 flex items-center gap-1 mb-1">
            <Search className="w-3 h-3 text-blue-600 dark:text-blue-400" /> Search Analysis:
          </label>
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2.5" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Type domain (e.g. kixo9, gameexch)..."
              className="w-full bg-slate-50 dark:bg-slate-900/80 border border-slate-200/90 dark:border-slate-800 rounded-lg h-8.5 pl-8 pr-7 text-xs text-slate-900 dark:text-slate-100 focus:outline-hidden focus:ring-2 focus:ring-blue-500/30 focus:border-blue-500 font-mono transition-all placeholder:text-slate-400"
            />
            {searchQuery && (
              <button
                onClick={() => setSearchQuery("")}
                className="absolute right-2 top-2 text-xs text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 font-bold cursor-pointer"
              >
                ✕
              </button>
            )}
          </div>
        </div>

        {/* SUGGESTED QUICK SELECT PILLS */}
        {filteredTasks.length > 0 && (
          <div className="mb-3">
            <label className="text-[11px] font-bold text-amber-600 dark:text-amber-400 flex items-center gap-1 mb-1">
              <Sparkles className="w-3 h-3" /> Quick Cases:
            </label>
            <div className="grid grid-cols-3 gap-1">
              {filteredTasks.slice(0, 3).map((item) => {
                const vname = item.video_name || "";
                const rawName = vname.includes("_") ? vname.split("_").pop() || "" : vname;
                const domainPart = rawName.replace(/\.(webm|mp4)$/i, "");
                const btnLabel = domainPart ? `#${item.id} ${domainPart.slice(0, 7)}` : `#${item.id}`;
                const isActive = activeTaskId === item.id.toString();
                return (
                  <button
                    key={item.id}
                    onClick={() => router.push(`/?task=${item.id}${tabParam}`)}
                    className={cn(
                      "text-[10px] font-mono px-1 py-1 rounded-md border text-center truncate transition-all cursor-pointer",
                      isActive
                        ? "bg-blue-600 text-white border-blue-600 font-bold shadow-xs"
                        : "bg-slate-100/80 dark:bg-slate-900/80 text-slate-700 dark:text-slate-300 border-slate-200/80 dark:border-slate-800 hover:bg-blue-50 dark:hover:bg-blue-950/40 hover:text-blue-700 dark:hover:text-blue-300 hover:border-blue-300 dark:hover:border-blue-800"
                    )}
                  >
                    {btnLabel}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* CASE SELECTION LIST */}
        <div>
          <h3 className="text-[10px] font-bold text-slate-400 dark:text-slate-500 uppercase tracking-wider mb-2 font-mono flex items-center gap-1.5">
            <ListFilter className="w-3 h-3" /> Case Selection List ({filteredTasks.length}):
          </h3>
          <div className="space-y-1 max-h-[380px] overflow-y-auto pr-1">
            {filteredTasks.length === 0 ? (
              <p className="text-xs text-slate-400 italic">No matching cases found.</p>
            ) : (
              filteredTasks
                .slice(
                  (Math.min(sidebarPage, Math.max(1, Math.ceil(filteredTasks.length / SIDEBAR_PAGE_SIZE))) - 1) * SIDEBAR_PAGE_SIZE,
                  Math.min(sidebarPage, Math.max(1, Math.ceil(filteredTasks.length / SIDEBAR_PAGE_SIZE))) * SIDEBAR_PAGE_SIZE
                )
                .map((task) => {
                const isActive = activeTaskId === task.id.toString();
                const cid = task.complaint_id;
                const prefix = cid ? `[${cid}] ` : `Task #${task.id}: `;
                const isKixo = task.video_name.includes("kixo9");
                const isGameexch = task.video_name.includes("gameexch");

                return (
                  <Link
                    key={task.id}
                    href={`/?task=${task.id}${tabParam}`}
                    className={cn(
                      "flex flex-col gap-1 px-3 py-2 rounded-lg text-xs transition-all border",
                      isActive
                        ? "bg-blue-50/90 text-blue-950 border-blue-200 font-semibold shadow-xs border-l-4 border-l-blue-600 dark:bg-blue-950/50 dark:text-blue-100 dark:border-blue-800/80 dark:border-l-blue-500"
                        : "text-slate-700 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white hover:bg-slate-100/70 dark:hover:bg-slate-800/60 border-slate-200/60 dark:border-slate-800/50"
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
                    <div className="text-[10px] text-slate-400 flex items-center justify-between pl-5 mt-0.5">
                      <div className="flex items-center gap-1.5 truncate">
                        <span className="text-slate-500 dark:text-slate-400 flex items-center gap-1 font-medium">
                          <User className="w-2.5 h-2.5 text-blue-500" />
                          <span className="truncate max-w-[90px]">{task.investigator_name || "Satyam"}</span>
                        </span>
                        {isKixo && <span className="text-amber-600 dark:text-amber-400 font-semibold">Merchant QR</span>}
                        {isGameexch && <span className="text-blue-600 dark:text-blue-400 font-semibold">Verified Auth</span>}
                        {task.status === "error" && (
                          <span className="text-rose-500 font-medium">Failed</span>
                        )}
                      </div>
                      {task.status === "processing" && (
                        <span className="text-blue-500 font-bold">{Math.round(task.progress * 100)}%</span>
                      )}
                    </div>
                  </Link>
                );
              })
            )}
          </div>
          <PaginationControls
            currentPage={sidebarPage}
            totalItems={filteredTasks.length}
            pageSize={SIDEBAR_PAGE_SIZE}
            onPageChange={setSidebarPage}
            compact
          />
        </div>
      </div>
    </div>
  );
}
