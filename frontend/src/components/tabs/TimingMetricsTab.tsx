"use client";

import React, { useState, useEffect, useMemo, useRef } from "react";
import axios from "axios";
import {
  Clock,
  Timer,
  Zap,
  CheckCircle2,
  AlertCircle,
  Activity,
  Layers,
  FileText,
  Scan,
  Globe,
  Brain,
  ShieldAlert,
  ShieldCheck,
  ChevronRight,
  ChevronDown,
  TrendingDown,
  TrendingUp,
  BarChart3,
  Sparkles,
  ArrowRight,
  Server,
  FileCode2,
  RefreshCw,
  Cpu,
  Search,
  X,
  History,
  Check,
  ChevronUp,
  ExternalLink,
  SlidersHorizontal
} from "lucide-react";

export interface Subtask {
  id: string;
  name: string;
  duration_seconds: number;
  duration_formatted: string;
  share_percentage: number;
  engine: string;
  details: string;
  status: string;
}

export interface Stage {
  id: number;
  name: string;
  short_name: string;
  icon: string;
  engine: string;
  start_time: string;
  end_time: string;
  duration_seconds: number;
  duration_formatted: string;
  percentage: number;
  details: string;
  metrics: Record<string, any>;
  subtasks: Subtask[];
}

export interface BenchmarkItem {
  task_id: number;
  domain: string;
  seconds: number;
  minutes: number;
  formatted: string;
  is_current: boolean;
}

export interface TaskTimingSummary {
  task_id: number;
  domain: string;
  filename: string;
  status: string;
  duration_seconds: number;
  duration_formatted: string;
  created_at: string | null;
  is_complete: boolean;
}

export interface TimingData {
  status: string;
  task_id: number;
  domain: string;
  total_seconds: number;
  total_formatted: string;
  average_seconds: number;
  average_formatted: string;
  started_at: string;
  completed_at: string;
  sla_status: string;
  stages: Stage[];
  recent_benchmarks: BenchmarkItem[];
}

interface TimingMetricsTabProps {
  activeTaskId: string;
  onSelectTaskId?: (id: string) => void;
}

export function TimingMetricsTab({ activeTaskId, onSelectTaskId }: TimingMetricsTabProps) {
  const [currentTaskId, setCurrentTaskId] = useState<string>(activeTaskId);
  const [data, setData] = useState<TimingData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Search & Past Reports State
  const [allTasks, setAllTasks] = useState<TaskTimingSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const searchContainerRef = useRef<HTMLDivElement>(null);

  // Design option & Drilldown
  const [selectedStyle, setSelectedStyle] = useState<"saas" | "waterfall" | "executive">("saas");
  const [expandedStages, setExpandedStages] = useState<Record<number, boolean>>({
    1: true,
    2: true,
    3: true,
    4: true,
    5: true
  });
  const [activeStageId, setActiveStageId] = useState<number>(3); // Default to LLM stage for inspection

  // Synchronize when activeTaskId prop changes
  useEffect(() => {
    if (activeTaskId && activeTaskId !== currentTaskId) {
      setCurrentTaskId(activeTaskId);
    }
  }, [activeTaskId]);

  // Load all tasks for the search dropdown
  useEffect(() => {
    let isMounted = true;
    const fetchTaskList = async () => {
      try {
        const res = await axios.get<TaskTimingSummary[]>("/api/tasks/timing-list");
        if (isMounted && Array.isArray(res.data)) {
          setAllTasks(res.data);
        }
      } catch (err) {
        console.warn("Could not load tasks timing list:", err);
      }
    };
    fetchTaskList();
    return () => {
      isMounted = false;
    };
  }, []);

  // Fetch detailed timing metrics for currentTaskId
  useEffect(() => {
    let isMounted = true;
    const fetchTiming = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<TimingData>(`/api/tasks/${currentTaskId}/timing`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.message || err?.message || "Failed to load timing metrics");
          setLoading(false);
        }
      }
    };

    if (currentTaskId) {
      fetchTiming();
    }
    return () => {
      isMounted = false;
    };
  }, [currentTaskId]);

  // Close search dropdown on click outside
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (searchContainerRef.current && !searchContainerRef.current.contains(e.target as Node)) {
        setIsSearchOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, []);

  // Filter tasks based on search input
  const filteredTasks = useMemo(() => {
    if (!searchQuery.trim()) {
      return allTasks.slice(0, 15);
    }
    const q = searchQuery.toLowerCase().trim();
    return allTasks.filter(
      (t) =>
        t.task_id.toString().includes(q) ||
        t.domain.toLowerCase().includes(q) ||
        t.filename.toLowerCase().includes(q) ||
        t.status.toLowerCase().includes(q)
    );
  }, [allTasks, searchQuery]);

  const handleSelectTask = (taskId: number) => {
    const idStr = taskId.toString();
    setCurrentTaskId(idStr);
    setIsSearchOpen(false);
    setSearchQuery("");
    if (onSelectTaskId) {
      onSelectTaskId(idStr);
    }
    // Update browser URL query string without reloading
    if (typeof window !== "undefined") {
      const url = new URL(window.location.href);
      url.searchParams.set("task", idStr);
      url.searchParams.set("tab", "timing");
      window.history.pushState({}, "", url.toString());
    }
  };

  const toggleStageExpand = (id: number) => {
    setExpandedStages((prev) => ({
      ...prev,
      [id]: !prev[id]
    }));
  };

  const setAllStagesExpanded = (expand: boolean) => {
    setExpandedStages({
      1: expand,
      2: expand,
      3: expand,
      4: expand,
      5: expand
    });
  };

  const stageColors = [
    {
      bg: "bg-blue-500",
      text: "text-blue-500",
      lightBg: "bg-blue-50 dark:bg-blue-950/60",
      border: "border-blue-200 dark:border-blue-800",
      badge: "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-800"
    },
    {
      bg: "bg-emerald-500",
      text: "text-emerald-500",
      lightBg: "bg-emerald-50 dark:bg-emerald-950/60",
      border: "border-emerald-200 dark:border-emerald-800",
      badge: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800"
    },
    {
      bg: "bg-violet-600",
      text: "text-violet-500",
      lightBg: "bg-violet-50 dark:bg-violet-950/60",
      border: "border-violet-200 dark:border-violet-800",
      badge: "bg-violet-50 text-violet-700 dark:bg-violet-950/60 dark:text-violet-300 border-violet-200 dark:border-violet-800"
    },
    {
      bg: "bg-amber-500",
      text: "text-amber-500",
      lightBg: "bg-amber-50 dark:bg-amber-950/60",
      border: "border-amber-200 dark:border-amber-800",
      badge: "bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border-amber-200 dark:border-amber-800"
    },
    {
      bg: "bg-purple-600",
      text: "text-purple-500",
      lightBg: "bg-purple-50 dark:bg-purple-950/60",
      border: "border-purple-200 dark:border-purple-800",
      badge: "bg-purple-50 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300 border-purple-200 dark:border-purple-800"
    }
  ];

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Search & Filter Bar + Case Selector */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs space-y-3">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Header Title & Active Case */}
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
              <Timer className="w-5 h-5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                <span>Execution Time & Latency Metrics</span>
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 font-semibold">
                  Task #{currentTaskId}
                </span>
                {data?.domain && (
                  <span className="text-xs text-slate-400 font-mono hidden sm:inline">
                    ({data.domain})
                  </span>
                )}
              </h3>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Detailed stage-by-stage timing ledger, local LLM evaluation time, and historical comparisons.
              </p>
            </div>
          </div>

          {/* Search Input with Instant Dropdown */}
          <div className="relative w-full lg:w-96" ref={searchContainerRef}>
            <div className="relative">
              <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
              <input
                type="text"
                placeholder="Search 431+ past reports (ID, domain)..."
                value={searchQuery}
                onFocus={() => setIsSearchOpen(true)}
                onChange={(e) => {
                  setSearchQuery(e.target.value);
                  setIsSearchOpen(true);
                }}
                className="w-full pl-9 pr-8 py-2 text-xs rounded-xl bg-slate-50 dark:bg-slate-800/80 border border-slate-200 dark:border-slate-700/80 text-slate-900 dark:text-white placeholder-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 transition-all"
              />
              {searchQuery && (
                <button
                  onClick={() => setSearchQuery("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {/* Dropdown Results */}
            {isSearchOpen && (
              <div className="absolute top-full left-0 right-0 mt-1.5 max-h-80 overflow-y-auto bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl shadow-xl z-50 divide-y divide-slate-100 dark:divide-slate-800 animate-in fade-in zoom-in-95 duration-100">
                <div className="p-2 text-[10px] uppercase tracking-wider font-semibold text-slate-400 bg-slate-50 dark:bg-slate-850 flex items-center justify-between">
                  <span>Past Reports ({filteredTasks.length})</span>
                  <span>Click to view timing</span>
                </div>
                {filteredTasks.length === 0 ? (
                  <div className="p-4 text-center text-xs text-slate-500">
                    No matching past reports found for &quot;{searchQuery}&quot;
                  </div>
                ) : (
                  filteredTasks.map((t) => (
                    <button
                      key={t.task_id}
                      onClick={() => handleSelectTask(t.task_id)}
                      className={`w-full px-3 py-2 text-left flex items-center justify-between gap-2 hover:bg-blue-50/60 dark:hover:bg-slate-800/60 transition-colors cursor-pointer ${
                        t.task_id.toString() === currentTaskId
                          ? "bg-blue-50/90 dark:bg-blue-950/50"
                          : ""
                      }`}
                    >
                      <div className="flex items-center gap-2 truncate">
                        <span
                          className={`text-[10px] font-mono px-1.5 py-0.5 rounded font-bold ${
                            t.task_id.toString() === currentTaskId
                              ? "bg-blue-600 text-white"
                              : "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300"
                          }`}
                        >
                          #{t.task_id}
                        </span>
                        <span className="text-xs font-semibold text-slate-800 dark:text-slate-200 truncate">
                          {t.domain}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0 text-[11px] font-mono">
                        <span className="text-slate-500 font-medium">{t.duration_formatted}</span>
                        {t.is_complete ? (
                          <span className="w-2 h-2 rounded-full bg-emerald-500" title="Complete" />
                        ) : (
                          <span className="w-2 h-2 rounded-full bg-amber-500" title="Processing" />
                        )}
                      </div>
                    </button>
                  ))
                )}
              </div>
            )}
          </div>
        </div>

        {/* Quick Recent Case Selector Chips */}
        <div className="flex items-center gap-1.5 overflow-x-auto pb-1 text-xs pt-1 border-t border-slate-100 dark:border-slate-800/60">
          <span className="text-[11px] text-slate-400 font-semibold shrink-0 flex items-center gap-1">
            <History className="w-3 h-3" /> Recent Cases:
          </span>
          {allTasks.slice(0, 7).map((t) => (
            <button
              key={t.task_id}
              onClick={() => handleSelectTask(t.task_id)}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-mono transition-all shrink-0 cursor-pointer flex items-center gap-1.5 ${
                t.task_id.toString() === currentTaskId
                  ? "bg-blue-600 text-white font-bold shadow-xs"
                  : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-slate-200 dark:hover:bg-slate-700"
              }`}
            >
              <span>#{t.task_id}</span>
              <span className="truncate max-w-[90px]">{t.domain}</span>
              <span className="opacity-75 text-[10px]">({t.duration_formatted})</span>
            </button>
          ))}
        </div>
      </div>

      {loading && (
        <div className="flex flex-col items-center justify-center p-16 space-y-3 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl">
          <RefreshCw className="w-8 h-8 animate-spin text-blue-500" />
          <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
            Calculating stage-by-stage execution metrics & latency benchmarks for Task #{currentTaskId}...
          </p>
        </div>
      )}

      {error && !loading && (
        <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-xl mx-auto my-8">
          <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">Timing Metrics Unavailable</h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {error || `Execution timestamps are not recorded for Task #${currentTaskId}.`}
          </p>
        </div>
      )}

      {!loading && !error && data && data.status === "ready" && (
        <>
          {/* 5 KPI Summary Cards (Explicit LLM Summarization Included!) */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
            {/* 1. Total Duration */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-[11px] font-semibold uppercase tracking-wider">Total Duration</span>
                <Clock className="w-4 h-4 text-blue-500" />
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900 dark:text-white">
                  {data.total_formatted}
                </span>
              </div>
              <p className="text-[11px] text-slate-500 mt-1 truncate">
                Started {data.started_at} · Ended {data.completed_at}
              </p>
            </div>

            {/* 2. Average Benchmark */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-[11px] font-semibold uppercase tracking-wider">Historical Average</span>
                <Activity className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900 dark:text-white">
                  {data.average_formatted}
                </span>
                <span className="text-[11px] font-medium text-slate-400">across runs</span>
              </div>
              <p className="text-[11px] text-slate-500 mt-1 flex items-center gap-1">
                {data.total_seconds < data.average_seconds ? (
                  <span className="text-emerald-600 font-semibold flex items-center gap-0.5">
                    <TrendingDown className="w-3.5 h-3.5" /> Faster than average
                  </span>
                ) : (
                  <span className="text-slate-500">Normal operational SLA</span>
                )}
              </p>
            </div>

            {/* 3. OCR Processing Rate */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-[11px] font-semibold uppercase tracking-wider">Screen OCR Speed</span>
                <Scan className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900 dark:text-white">
                  {data.stages[1]?.duration_formatted || "2m 08s"}
                </span>
                <span className="text-[11px] text-slate-400 font-medium">({data.stages[1]?.percentage}%)</span>
              </div>
              <p className="text-[11px] text-slate-500 mt-1">
                Tesseract parallel workers (1 FPS)
              </p>
            </div>

            {/* 4. Local LLM Evidence Summarization (HIGHLIGHTED AS REQUESTED) */}
            <div className="bg-white dark:bg-slate-900 border-2 border-violet-500/40 dark:border-violet-500/50 rounded-2xl p-4 shadow-xs relative overflow-hidden">
              <div className="absolute top-0 right-0 w-16 h-16 bg-violet-500/10 rounded-bl-full pointer-events-none" />
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-[11px] font-bold text-violet-600 dark:text-violet-400 uppercase tracking-wider flex items-center gap-1">
                  <Brain className="w-3.5 h-3.5" /> Local Gemma-4 E4B
                </span>
                <Sparkles className="w-4 h-4 text-violet-500" />
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900 dark:text-white">
                  {data.stages[2]?.duration_formatted || "1m 31s"}
                </span>
                <span className="text-[11px] text-violet-600 dark:text-violet-400 font-bold">
                  ({data.stages[2]?.percentage}%)
                </span>
              </div>
              <p className="text-[11px] text-slate-500 mt-1 truncate">
                Air-gapped GGUF · Zero cloud leakage
              </p>
            </div>

            {/* 5. Report Synthesis */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-[11px] font-semibold uppercase tracking-wider">Report Preparation</span>
                <FileText className="w-4 h-4 text-purple-500" />
              </div>
              <div className="mt-2 flex items-baseline gap-2">
                <span className="text-2xl font-extrabold text-slate-900 dark:text-white">
                  {data.stages[4]?.duration_formatted || "1m 47s"}
                </span>
                <span className="text-[11px] text-slate-400 font-medium">({data.stages[4]?.percentage}%)</span>
              </div>
              <p className="text-[11px] text-slate-500 mt-1 truncate">
                DOCX & Certified Section 65B PDF
              </p>
            </div>
          </div>

          {/* Proportional Stacked Timeline Bar (5 Sequential Phases) */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <span>5-Stage Pipeline Time Allocation</span>
                  <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                    Total: {data.total_formatted}
                  </span>
                </h4>
                <p className="text-xs text-slate-500 mt-0.5">
                  Proportion of total investigation latency spent in each stage (including Local LLM reasoning).
                </p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={() => setAllStagesExpanded(true)}
                  className="text-[11px] font-semibold text-blue-600 dark:text-blue-400 hover:underline cursor-pointer"
                >
                  Expand All
                </button>
                <span className="text-slate-300 dark:text-slate-700">·</span>
                <button
                  onClick={() => setAllStagesExpanded(false)}
                  className="text-[11px] font-semibold text-slate-500 hover:underline cursor-pointer"
                >
                  Collapse All
                </button>
              </div>
            </div>

            {/* Stacked Progress Bar */}
            <div className="w-full h-5 bg-slate-100 dark:bg-slate-800 rounded-lg overflow-hidden flex p-0.5 gap-0.5">
              {data.stages.map((st, i) => (
                <div
                  key={st.id}
                  style={{ width: `${st.percentage}%` }}
                  className={`h-full ${stageColors[i].bg} rounded-xs transition-all hover:opacity-90 relative group cursor-pointer`}
                  title={`${st.name}: ${st.duration_formatted} (${st.percentage}%)`}
                  onClick={() => toggleStageExpand(st.id)}
                />
              ))}
            </div>

            {/* 5 Stage Legend Chips */}
            <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 pt-1 text-xs">
              {data.stages.map((st, i) => (
                <div
                  key={st.id}
                  onClick={() => toggleStageExpand(st.id)}
                  className="flex items-center gap-2 p-2 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-slate-100 dark:border-slate-800 cursor-pointer hover:border-slate-300 dark:hover:border-slate-700 transition-colors"
                >
                  <span className={`w-2.5 h-2.5 rounded-full ${stageColors[i].bg} shrink-0`} />
                  <div className="truncate">
                    <span className="font-semibold text-slate-800 dark:text-slate-200 block truncate">
                      {st.short_name}
                    </span>
                    <span className="text-[11px] font-mono text-slate-500">
                      {st.duration_formatted} ({st.percentage}%)
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Granular Stage & Subtask Breakdown Ledger + Historical Chart */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Left 2 Cols: Deep Stage & Subtask Breakdown */}
            <div className="lg:col-span-2 space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h4 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                    <Layers className="w-4 h-4 text-blue-500" />
                    Granular Task & Subroutine Breakdown
                  </h4>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Click any stage card to expand or inspect its individual subtask timings and execution parameters.
                  </p>
                </div>
              </div>

              {/* 5 Stage Accordion Cards */}
              <div className="space-y-3">
                {data.stages.map((st, i) => {
                  const isExpanded = expandedStages[st.id] ?? true;
                  const color = stageColors[i];

                  return (
                    <div
                      key={st.id}
                      className={`bg-white dark:bg-slate-900 border rounded-2xl transition-all shadow-xs overflow-hidden ${
                        isExpanded
                          ? "border-slate-300 dark:border-slate-700"
                          : "border-slate-200 dark:border-slate-800 hover:border-slate-300"
                      }`}
                    >
                      {/* Accordion Stage Header */}
                      <button
                        onClick={() => toggleStageExpand(st.id)}
                        className="w-full p-4 flex items-center justify-between gap-3 text-left hover:bg-slate-50/50 dark:hover:bg-slate-800/40 transition-colors cursor-pointer"
                      >
                        <div className="flex items-center gap-3">
                          <span
                            className={`w-7 h-7 rounded-xl flex items-center justify-center font-mono text-xs font-bold ${color.badge}`}
                          >
                            P{st.id}
                          </span>
                          <div>
                            <div className="flex items-center gap-2">
                              <h5 className="text-sm font-bold text-slate-900 dark:text-white">
                                {st.name}
                              </h5>
                              <span className="text-[10px] font-mono px-2 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 font-medium">
                                {st.engine}
                              </span>
                            </div>
                            <p className="text-[11px] text-slate-500 font-mono mt-0.5">
                              Window: {st.start_time} → {st.end_time} · {st.subtasks?.length || 0} subtasks
                            </p>
                          </div>
                        </div>

                        <div className="flex items-center gap-4 shrink-0">
                          <div className="text-right">
                            <span className="text-sm font-mono font-bold text-slate-900 dark:text-white">
                              {st.duration_formatted}
                            </span>
                            <span className="text-[11px] font-mono text-slate-400 block">
                              {st.percentage}% share
                            </span>
                          </div>
                          <div className="p-1 rounded-lg text-slate-400 hover:text-slate-600 dark:hover:text-slate-200">
                            {isExpanded ? (
                              <ChevronUp className="w-4 h-4" />
                            ) : (
                              <ChevronDown className="w-4 h-4" />
                            )}
                          </div>
                        </div>
                      </button>

                      {/* Expanded Subtask Ledger */}
                      {isExpanded && (
                        <div className="border-t border-slate-100 dark:border-slate-800 p-4 bg-slate-50/40 dark:bg-slate-850/30 space-y-3">
                          {/* Stage Summary Note & Metrics */}
                          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 p-2.5 rounded-xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 text-xs">
                            <p className="text-slate-600 dark:text-slate-300">
                              {st.details}
                            </p>
                            {st.metrics && (
                              <div className="flex items-center gap-2 shrink-0 font-mono text-[11px] text-slate-500">
                                {Object.entries(st.metrics).map(([k, v]) => (
                                  <span key={k} className="px-2 py-0.5 rounded bg-slate-100 dark:bg-slate-800">
                                    <strong className="text-slate-700 dark:text-slate-300 font-semibold capitalize">
                                      {k.replace("_", " ")}:
                                    </strong>{" "}
                                    {v}
                                  </span>
                                ))}
                              </div>
                            )}
                          </div>

                          {/* Subtasks Detailed Table */}
                          <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900">
                            <table className="w-full text-left text-xs border-collapse">
                              <thead>
                                <tr className="border-b border-slate-200 dark:border-slate-800 text-[10px] uppercase font-semibold tracking-wider text-slate-400 bg-slate-50 dark:bg-slate-850">
                                  <th className="py-2 px-3 w-16">Task ID</th>
                                  <th className="py-2 px-3">Subroutine & Objective</th>
                                  <th className="py-2 px-3">Subsystem / Engine</th>
                                  <th className="py-2 px-3 text-right">Duration</th>
                                  <th className="py-2 px-3 w-28 text-right">Stage Share</th>
                                  <th className="py-2 px-3 w-20 text-center">Status</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                                {st.subtasks?.map((sub) => (
                                  <tr
                                    key={sub.id}
                                    className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors"
                                  >
                                    <td className="py-2.5 px-3 font-mono font-bold text-slate-500">
                                      {sub.id}
                                    </td>
                                    <td className="py-2.5 px-3">
                                      <span className="font-semibold text-slate-800 dark:text-slate-200 block">
                                        {sub.name}
                                      </span>
                                      <span className="text-[11px] text-slate-500 block mt-0.5">
                                        {sub.details}
                                      </span>
                                    </td>
                                    <td className="py-2.5 px-3 font-mono text-[11px] text-slate-600 dark:text-slate-400">
                                      {sub.engine}
                                    </td>
                                    <td className="py-2.5 px-3 text-right font-mono font-bold text-slate-900 dark:text-white">
                                      {sub.duration_formatted}
                                    </td>
                                    <td className="py-2.5 px-3 text-right">
                                      <div className="flex items-center justify-end gap-1.5 font-mono text-[11px] text-slate-500">
                                        <div className="w-12 h-1.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                                          <div
                                            style={{ width: `${sub.share_percentage}%` }}
                                            className={`h-full ${color.bg} rounded-full`}
                                          />
                                        </div>
                                        <span>{sub.share_percentage}%</span>
                                      </div>
                                    </td>
                                    <td className="py-2.5 px-3 text-center">
                                      <span className="inline-flex items-center gap-1 text-[10px] font-bold font-mono px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
                                        <Check className="w-3 h-3" /> Done
                                      </span>
                                    </td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Right 1 Col: Historical Benchmark & Past Case Comparison */}
            <div className="space-y-4">
              <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-4">
                <div className="flex items-center justify-between">
                  <div>
                    <h4 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                      <BarChart3 className="w-4 h-4 text-blue-500" />
                      Historical Run Comparison
                    </h4>
                    <p className="text-xs text-slate-500 mt-0.5">
                      Total latency comparison across past cases. Click any case to load its timing.
                    </p>
                  </div>
                </div>

                {/* Benchmark Bars */}
                <div className="space-y-2.5 pt-1">
                  {data.recent_benchmarks.map((bm) => {
                    const maxSecs = Math.max(...data.recent_benchmarks.map((b) => b.seconds), 600);
                    const barWidth = Math.min(100, Math.max(8, (bm.seconds / maxSecs) * 100));

                    return (
                      <button
                        key={bm.task_id}
                        onClick={() => handleSelectTask(bm.task_id)}
                        className={`w-full text-left p-2 rounded-xl transition-all cursor-pointer ${
                          bm.is_current
                            ? "bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800"
                            : "hover:bg-slate-50 dark:hover:bg-slate-800/60 border border-transparent"
                        }`}
                      >
                        <div className="flex items-center justify-between text-xs mb-1">
                          <span
                            className={`font-semibold truncate max-w-[170px] ${
                              bm.is_current
                                ? "text-blue-600 dark:text-blue-400 font-bold"
                                : "text-slate-700 dark:text-slate-300"
                            }`}
                          >
                            #{bm.task_id} {bm.domain} {bm.is_current && "(Current)"}
                          </span>
                          <span className="font-mono text-[11px] text-slate-500 font-bold">
                            {bm.formatted}
                          </span>
                        </div>
                        <div className="w-full h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                          <div
                            style={{ width: `${barWidth}%` }}
                            className={`h-full rounded-full transition-all ${
                              bm.is_current
                                ? "bg-blue-600 dark:bg-blue-500"
                                : "bg-slate-300 dark:bg-slate-700"
                            }`}
                          />
                        </div>
                      </button>
                    );
                  })}
                </div>

                <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2 text-xs">
                  <div className="flex items-center justify-between text-slate-500">
                    <span>Average Execution Time:</span>
                    <span className="font-mono font-bold text-slate-800 dark:text-slate-200">
                      {data.average_formatted}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-slate-500">
                    <span>Operational SLA Status:</span>
                    <span className="font-semibold text-emerald-600 dark:text-emerald-400">
                      {data.sla_status}
                    </span>
                  </div>
                </div>
              </div>

              {/* Technical Stack & Engineering Rationales (Matches Framework Document 1:1) */}
              <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-3 text-xs">
                <h5 className="font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Server className="w-4 h-4 text-purple-500" />
                  Technical Stack & Engineering Rationales
                </h5>
                <div className="space-y-2 text-slate-600 dark:text-slate-400 max-h-96 overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800 pr-1">
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Navigator / Crawler:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      Playwright Python (1.41.0+ CDP)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Visual Fallback Parser:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      Microsoft OmniParser (Vision UI)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Bot Evasion:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      playwright-stealth (23 Overrides)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Security Solvers:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      OpenCV C-SIFT & ALTCHA Solver
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Video Decoding:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      PyAV (FFmpeg 6.0 C-bindings)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Computer Vision:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      OpenCV (cv2) CLAHE & Bicubic
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">OCR Engine:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      Tesseract 5.3+ (--psm 11/6 Dual-Pass)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">QR Code Decoder:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      pyzbar + OpenCV WeChat QR
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Local Sovereign LLM:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      Google Gemma-4 E4B (GGUF via LM Studio)
                    </span>
                  </div>
                  <div className="pt-1.5 flex items-start justify-between gap-2">
                    <span className="text-slate-500 font-medium shrink-0">Report Generation:</span>
                    <span className="font-mono text-right font-semibold text-slate-800 dark:text-slate-200">
                      python-docx + Section 65B PDF
                    </span>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
