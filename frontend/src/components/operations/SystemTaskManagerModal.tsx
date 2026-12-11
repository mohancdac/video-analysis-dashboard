"use client";

import { useState, useEffect, useRef } from "react";
import axios from "axios";
import { 
  Activity, 
  CheckCircle2, 
  XCircle, 
  RotateCw, 
  Trash2, 
  Server, 
  X, 
  AlertTriangle,
  Play,
  StopCircle,
  ExternalLink,
  User
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { toast } from "sonner";

export interface ActiveTask {
  id: number;
  original_filename: string;
  status: string;
  progress: number;
  crawler_state?: string;
  current_phase?: string;
  investigator_name?: string;
  investigator_username?: string;
  created_at?: string;
}

export function SystemTaskManagerModal() {
  const [isOpen, setIsOpen] = useState(false);
  const [activeTasks, setActiveTasks] = useState<ActiveTask[]>([]);
  const [isBackendHealthy, setIsBackendHealthy] = useState<boolean | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [cancellingId, setCancellingId] = useState<number | null>(null);
  const [cleaningStale, setCleaningStale] = useState(false);
  const consecutiveFailuresRef = useRef<number>(0);

  const fetchStatus = async () => {
    try {
      const [healthRes, tasksRes] = await Promise.all([
        axios.get("/api/health", { timeout: 5000 }).catch(() => null),
        axios.get("/api/tasks/active", { timeout: 5000 }).catch(() => null),
      ]);

      const isHealthy = healthRes?.status === 200 || tasksRes?.status === 200;

      if (isHealthy) {
        consecutiveFailuresRef.current = 0;
        setIsBackendHealthy(true);
        if (tasksRes?.data && Array.isArray(tasksRes.data)) {
          setActiveTasks(tasksRes.data);
        }
      } else {
        consecutiveFailuresRef.current += 1;
        // Require 3 consecutive failed cycles (12 seconds) before marking API offline
        // to prevent false "API Offline" flickers during heavy CPU / video processing spikes
        if (consecutiveFailuresRef.current >= 3) {
          setIsBackendHealthy(false);
          setActiveTasks([]);
        }
      }
    } catch {
      consecutiveFailuresRef.current += 1;
      if (consecutiveFailuresRef.current >= 3) {
        setIsBackendHealthy(false);
        setActiveTasks([]);
      }
    }
  };

  useEffect(() => {
    fetchStatus();
    const interval = setInterval(() => {
      if (typeof document !== "undefined" && document.hidden) return;
      fetchStatus();
    }, 4000);

    const handleVisibilityChange = () => {
      if (typeof document !== "undefined" && !document.hidden) {
        fetchStatus();
      }
    };
    document.addEventListener("visibilitychange", handleVisibilityChange);

    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
    };
  }, []);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setIsOpen(false);
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen]);

  const handleCancelTask = async (taskId: number) => {
    setCancellingId(taskId);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/cancel`);
      toast.success(res.data.message || `Task #${taskId} cancelled.`);
      await fetchStatus();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "Failed to cancel task");
    } finally {
      setCancellingId(null);
    }
  };

  const handleCleanStale = async () => {
    setCleaningStale(true);
    try {
      const res = await axios.post("/api/system/clean-stale");
      toast.success(`Cleaned ${res.data.cleaned_tasks} stale/interrupted tasks.`);
      await fetchStatus();
    } catch (err: any) {
      toast.error("Failed to clean stale tasks");
    } finally {
      setCleaningStale(false);
    }
  };

  return (
    <>
      {/* Header Trigger Button */}
      <div className="flex items-center gap-3">
        <button
          onClick={() => {
            setIsOpen(true);
            fetchStatus();
          }}
          className={`flex items-center gap-2 px-3 py-1.5 rounded-lg text-xs font-semibold border transition-all ${
            activeTasks.length > 0
              ? "bg-amber-500/10 border-amber-500/30 text-amber-500 hover:bg-amber-500/20 animate-pulse"
              : isBackendHealthy === true
              ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-500 hover:bg-emerald-500/20"
              : isBackendHealthy === null
              ? "bg-slate-500/10 border-slate-500/30 text-slate-500"
              : "bg-red-500/10 border-red-500/30 text-red-500 hover:bg-red-500/20"
          }`}
          title="Click to manage ongoing tasks and view server status"
        >
          <Activity className="w-3.5 h-3.5" />
          <span>
            {activeTasks.length > 0
              ? `${activeTasks.length} Active Job${activeTasks.length > 1 ? "s" : ""}`
              : isBackendHealthy === true
              ? "System Healthy"
              : isBackendHealthy === null
              ? "Connecting..."
              : "API Offline"}
          </span>
          <span
            className={`w-2 h-2 rounded-full ${
              activeTasks.length > 0
                ? "bg-amber-500 animate-ping"
                : isBackendHealthy === true
                ? "bg-emerald-500"
                : isBackendHealthy === null
                ? "bg-slate-400 animate-pulse"
                : "bg-red-500"
            }`}
          />
        </button>
      </div>

      {/* Modal Backdrop */}
      {isOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-150">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl w-full max-w-2xl shadow-2xl overflow-hidden flex flex-col max-h-[85vh]">
            {/* Modal Header */}
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-emerald-500/10 dark:bg-emerald-500/20 flex items-center justify-center text-emerald-600 dark:text-emerald-400">
                  <Server className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                    Task & Server Activity Manager
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Monitor running background crawlers, cancel hung jobs, and release ports.
                  </p>
                </div>
              </div>
              <button
                onClick={() => setIsOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Modal Body */}
            <div className="p-6 overflow-y-auto space-y-6">
              {/* System & Port Status Cards */}
              <div className="grid grid-cols-3 gap-3">
                <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-1">
                    FastAPI Engine (8000)
                  </span>
                  <div className="flex items-center gap-2">
                    {isBackendHealthy === true ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    ) : isBackendHealthy === null ? (
                      <RotateCw className="w-4 h-4 text-slate-400 animate-spin" />
                    ) : (
                      <XCircle className="w-4 h-4 text-red-500" />
                    )}
                    <span className="text-xs font-bold text-slate-800 dark:text-slate-200">
                      {isBackendHealthy === true
                        ? "Connected"
                        : isBackendHealthy === null
                        ? "Checking..."
                        : "Disconnected"}
                    </span>
                  </div>
                </div>

                <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-1">
                    Next.js Frontend (3000)
                  </span>
                  <div className="flex items-center gap-2">
                    <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    <span className="text-xs font-bold text-slate-800 dark:text-slate-200">
                      Active
                    </span>
                  </div>
                </div>

                <div className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400 block mb-1">
                    Active Workers
                  </span>
                  <div className="flex items-center gap-2">
                    <Activity className="w-4 h-4 text-amber-500" />
                    <span className="text-xs font-bold text-slate-800 dark:text-slate-200">
                      {activeTasks.length} Processing
                    </span>
                  </div>
                </div>
              </div>

              {/* Active Tasks Section */}
              <div>
                <div className="flex items-center justify-between mb-3">
                  <h4 className="text-xs font-bold uppercase tracking-wider text-slate-500 dark:text-slate-400 flex items-center gap-2">
                    <span>Active & Pending Jobs</span>
                    <Badge variant="outline" className="text-[10px]">
                      {activeTasks.length}
                    </Badge>
                  </h4>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={fetchStatus}
                      className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 text-xs flex items-center gap-1 font-medium transition-colors"
                    >
                      <RotateCw className="w-3.5 h-3.5" />
                      <span>Refresh</span>
                    </button>
                    <button
                      onClick={handleCleanStale}
                      disabled={cleaningStale}
                      className="px-2.5 py-1.5 rounded-lg text-slate-600 dark:text-slate-300 hover:text-red-600 dark:hover:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/40 text-xs flex items-center gap-1.5 font-medium border border-slate-200 dark:border-slate-800 transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                      <span>Clean Stale Tasks</span>
                    </button>
                  </div>
                </div>

                {activeTasks.length === 0 ? (
                  <div className="p-8 text-center border border-dashed border-slate-200 dark:border-slate-800 rounded-xl bg-slate-50/50 dark:bg-slate-900/30">
                    <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2 opacity-80" />
                    <p className="text-xs font-bold text-slate-700 dark:text-slate-300">
                      All background tasks completed
                    </p>
                    <p className="text-[11px] text-slate-400 mt-0.5">
                      No crawlers or analysis workers are currently consuming ports or CPU.
                    </p>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {activeTasks.map((t) => (
                      <div
                        key={t.id}
                        className="p-4 rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 shadow-sm flex flex-col gap-3"
                      >
                        <div className="flex items-center justify-between">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                              #{t.id}
                            </span>
                            <span className="text-xs font-bold text-slate-900 dark:text-slate-100 truncate max-w-xs">
                              {t.original_filename}
                            </span>
                            <Badge
                              className={`text-[10px] uppercase font-bold ${
                                t.status === "processing"
                                  ? "bg-blue-500/10 text-blue-500 border-blue-500/30"
                                  : t.status === "waiting_for_otp"
                                  ? "bg-amber-500/10 text-amber-500 border-amber-500/30"
                                  : "bg-slate-500/10 text-slate-500 border-slate-500/30"
                              }`}
                            >
                              {t.crawler_state || t.status}
                            </Badge>
                            <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-slate-700 dark:text-slate-300 bg-blue-50/80 dark:bg-blue-950/40 border border-blue-200/80 dark:border-blue-800/60 px-2 py-0.5 rounded-full">
                              <User className="w-2.5 h-2.5 text-blue-600 dark:text-blue-400" />
                              <span>{t.investigator_name || "Satyam"}</span>
                              <span className="text-[9px] text-slate-400 font-mono">@{t.investigator_username || "satyam"}</span>
                            </span>
                          </div>
                          <button
                            onClick={() => handleCancelTask(t.id)}
                            disabled={cancellingId === t.id}
                            className="px-2.5 py-1 rounded-lg bg-red-500/10 hover:bg-red-500/20 text-red-600 dark:text-red-400 text-xs font-semibold flex items-center gap-1 transition-colors border border-red-500/20"
                          >
                            <StopCircle className="w-3.5 h-3.5" />
                            <span>{cancellingId === t.id ? "Cancelling..." : "Cancel Job"}</span>
                          </button>
                        </div>

                        {/* Progress Bar */}
                        <div className="space-y-1">
                          <div className="flex justify-between text-[11px] text-slate-500">
                            <span>Phase: {t.current_phase || "analyzing"}</span>
                            <span>{Math.round(t.progress * 100)}%</span>
                          </div>
                          <Progress value={Math.round(t.progress * 100)} className="h-1.5" />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Modal Footer */}
            <div className="px-6 py-3 border-t border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50 flex items-center justify-between text-xs text-slate-500">
              <span>CLI Manager: <code className="font-mono bg-slate-200 dark:bg-slate-800 px-1.5 py-0.5 rounded text-[11px]">./dev.sh status</code></span>
              <button
                onClick={() => setIsOpen(false)}
                className="px-4 py-1.5 rounded-lg bg-slate-900 dark:bg-slate-100 text-white dark:text-slate-900 text-xs font-bold hover:opacity-90 transition-opacity"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
