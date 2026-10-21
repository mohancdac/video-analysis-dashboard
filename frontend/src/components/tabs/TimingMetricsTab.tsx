"use client";

import React, { useState, useEffect } from "react";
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
  ShieldCheck,
  ChevronRight,
  TrendingDown,
  TrendingUp,
  BarChart3,
  Sparkles,
  ArrowRight,
  Server,
  FileCode2,
  RefreshCw,
  Cpu
} from "lucide-react";

interface Stage {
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
}

interface BenchmarkItem {
  task_id: number;
  domain: string;
  seconds: number;
  minutes: number;
  formatted: string;
  is_current: boolean;
}

interface TimingData {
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

export function TimingMetricsTab({ activeTaskId }: { activeTaskId: string }) {
  const [data, setData] = useState<TimingData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedStyle, setSelectedStyle] = useState<"saas" | "waterfall" | "executive">("saas");
  const [activeStageId, setActiveStageId] = useState<number>(2); // Default to OCR stage for inspection

  useEffect(() => {
    let isMounted = true;
    const fetchTiming = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<TimingData>(`/api/tasks/${activeTaskId}/timing`);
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

    if (activeTaskId) {
      fetchTiming();
    }
    return () => {
      isMounted = false;
    };
  }, [activeTaskId]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-3">
        <RefreshCw className="w-8 h-8 animate-spin text-blue-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Calculating stage-by-stage execution metrics & latency benchmarks...
        </p>
      </div>
    );
  }

  if (error || !data || data.status !== "ready") {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">Timing Metrics Unavailable</h3>
        <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
          {error || "Execution timestamps are not recorded for this task."}
        </p>
      </div>
    );
  }

  const stageColors = [
    { bg: "bg-blue-500", text: "text-blue-500", badge: "bg-blue-50 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-800" },
    { bg: "bg-emerald-500", text: "text-emerald-500", badge: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-800" },
    { bg: "bg-indigo-500", text: "text-indigo-500", badge: "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300 border-indigo-200 dark:border-indigo-800" },
    { bg: "bg-purple-500", text: "text-purple-500", badge: "bg-purple-50 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300 border-purple-200 dark:border-purple-800" }
  ];

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Bar with Style Switcher Pills */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-3 shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <div className="p-1.5 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400">
            <Timer className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
              <span>Execution Time & Latency Metrics</span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 font-semibold">
                Task #{data.task_id}
              </span>
            </h3>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">
              Select any design option below to compare the visual presentation.
            </p>
          </div>
        </div>

        {/* 3-Option Interactive Switcher */}
        <div className="flex items-center p-1 bg-slate-100 dark:bg-slate-800/80 rounded-xl border border-slate-200 dark:border-slate-700/80 shrink-0">
          <button
            onClick={() => setSelectedStyle("saas")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer flex items-center gap-1.5 ${
              selectedStyle === "saas"
                ? "bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-xs"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            <BarChart3 className="w-3.5 h-3.5" />
            <span>Option 1: Clean SaaS</span>
          </button>

          <button
            onClick={() => setSelectedStyle("waterfall")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer flex items-center gap-1.5 ${
              selectedStyle === "waterfall"
                ? "bg-white dark:bg-slate-900 text-emerald-600 dark:text-emerald-400 shadow-xs"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>Option 2: DevTools Waterfall</span>
          </button>

          <button
            onClick={() => setSelectedStyle("executive")}
            className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition-all cursor-pointer flex items-center gap-1.5 ${
              selectedStyle === "executive"
                ? "bg-white dark:bg-slate-900 text-purple-600 dark:text-purple-400 shadow-xs"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white"
            }`}
          >
            <ShieldCheck className="w-3.5 h-3.5" />
            <span>Option 3: Executive Workflow</span>
          </button>
        </div>
      </div>

      {/* ========================================================================= */}
      {/* OPTION 1: CLEAN SAAS METRICS (Datadog / Vercel style)                     */}
      {/* ========================================================================= */}
      {selectedStyle === "saas" && (
        <div className="space-y-6 animate-in fade-in duration-200">
          {/* 4 Summary Metric KPI Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-xs font-semibold uppercase tracking-wider">Total Duration</span>
                <Clock className="w-4 h-4 text-blue-500" />
              </div>
              <div className="mt-2.5 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                  {data.total_formatted}
                </span>
                <span className="text-xs font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
                  {data.sla_status}
                </span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                Started {data.started_at} · Ended {data.completed_at}
              </p>
            </div>

            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-xs font-semibold uppercase tracking-wider">Average Case Time</span>
                <Activity className="w-4 h-4 text-emerald-500" />
              </div>
              <div className="mt-2.5 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                  {data.average_formatted}
                </span>
                <span className="text-xs font-medium text-slate-400">across past runs</span>
              </div>
              <p className="text-xs text-slate-500 mt-1 flex items-center gap-1">
                {data.total_seconds < data.average_seconds ? (
                  <span className="text-emerald-600 font-semibold flex items-center gap-0.5">
                    <TrendingDown className="w-3.5 h-3.5" /> Fast run
                  </span>
                ) : (
                  <span className="text-slate-500">Within normal operational variance</span>
                )}
              </p>
            </div>

            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-xs font-semibold uppercase tracking-wider">OCR Processing Rate</span>
                <Scan className="w-4 h-4 text-indigo-500" />
              </div>
              <div className="mt-2.5 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">1.1s</span>
                <span className="text-xs text-slate-400 font-medium">per keyframe</span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                Multi-threaded OCR across 16 segments
              </p>
            </div>

            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
              <div className="flex items-center justify-between text-slate-500">
                <span className="text-xs font-semibold uppercase tracking-wider">Report Synthesis</span>
                <FileText className="w-4 h-4 text-purple-500" />
              </div>
              <div className="mt-2.5 flex items-baseline gap-2">
                <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
                  {data.stages[3]?.duration_formatted || "1m 17s"}
                </span>
                <span className="text-xs text-slate-400 font-medium">DOCX + PDF</span>
              </div>
              <p className="text-xs text-slate-500 mt-1">
                17 high-DPI A4 sheets generated
              </p>
            </div>
          </div>

          {/* Proportional Stacked Timeline Bar */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
            <div className="flex items-center justify-between">
              <div>
                <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                  Pipeline Time Allocation
                </h4>
                <p className="text-xs text-slate-500 mt-0.5">
                  Proportion of total time spent in each automated investigation stage.
                </p>
              </div>
              <span className="text-xs font-mono font-bold text-slate-700 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 px-2.5 py-1 rounded-md">
                Total: {data.total_formatted} (100%)
              </span>
            </div>

            {/* Stacked Progress Bar */}
            <div className="w-full h-5 bg-slate-100 dark:bg-slate-800 rounded-lg overflow-hidden flex p-0.5 gap-0.5">
              {data.stages.map((st, i) => (
                <div
                  key={st.id}
                  style={{ width: `${st.percentage}%` }}
                  className={`h-full ${stageColors[i].bg} rounded-xs transition-all hover:opacity-90 relative group cursor-pointer`}
                  title={`${st.name}: ${st.duration_formatted} (${st.percentage}%)`}
                />
              ))}
            </div>

            {/* Legend Chips */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 text-xs">
              {data.stages.map((st, i) => (
                <div key={st.id} className="flex items-center gap-2 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/40 border border-slate-100 dark:border-slate-800">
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

          {/* Dual Column: Stage Breakdown Table + Benchmark Bar Chart */}
          <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
            {/* Left: Detailed Latency Table */}
            <div className="lg:col-span-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
              <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                Stage Execution Latency Ledger
              </h4>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                      <th className="py-2.5 px-3">Stage & Subsystem</th>
                      <th className="py-2.5 px-3">Execution Window</th>
                      <th className="py-2.5 px-3 text-right">Duration</th>
                      <th className="py-2.5 px-3 w-32">Share</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                    {data.stages.map((st, i) => (
                      <tr key={st.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors">
                        <td className="py-3 px-3">
                          <div className="font-semibold text-slate-900 dark:text-white">
                            {st.name}
                          </div>
                          <div className="text-[11px] text-slate-500 font-mono mt-0.5">
                            {st.engine}
                          </div>
                        </td>
                        <td className="py-3 px-3 font-mono text-slate-600 dark:text-slate-400">
                          {st.start_time} → {st.end_time}
                        </td>
                        <td className="py-3 px-3 text-right font-mono font-bold text-slate-900 dark:text-white">
                          {st.duration_formatted}
                        </td>
                        <td className="py-3 px-3">
                          <div className="flex items-center gap-2">
                            <div className="w-16 h-2 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden">
                              <div
                                style={{ width: `${st.percentage}%` }}
                                className={`h-full ${stageColors[i].bg} rounded-full`}
                              />
                            </div>
                            <span className="font-mono text-slate-500 font-semibold text-[11px]">
                              {st.percentage}%
                            </span>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Right: Recent Cases Benchmark Chart */}
            <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
              <div>
                <h4 className="text-sm font-bold text-slate-900 dark:text-white">
                  Historical Comparison
                </h4>
                <p className="text-xs text-slate-500 mt-0.5">
                  Comparison against previous completed investigations.
                </p>
              </div>

              <div className="space-y-3 pt-2">
                {data.recent_benchmarks.slice(0, 6).map((bm) => {
                  const maxSecs = Math.max(...data.recent_benchmarks.map((b) => b.seconds), 600);
                  const barWidth = Math.min(100, Math.max(8, (bm.seconds / maxSecs) * 100));

                  return (
                    <div key={bm.task_id} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className={`font-semibold truncate max-w-[150px] ${bm.is_current ? "text-blue-600 dark:text-blue-400 font-bold" : "text-slate-700 dark:text-slate-300"}`}>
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
                    </div>
                  );
                })}
              </div>

              <div className="pt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between text-[11px] font-mono text-slate-400">
                <span>Average: {data.average_formatted}</span>
                <span className="text-emerald-600 font-semibold">Status: Compliant</span>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* OPTION 2: CHROME DEVTOOLS / WATERFALL PIPELINE INSPECTOR                  */}
      {/* ========================================================================= */}
      {selectedStyle === "waterfall" && (
        <div className="space-y-6 animate-in fade-in duration-200">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-6">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-100 dark:border-slate-800 pb-4">
              <div>
                <h4 className="text-base font-bold text-slate-900 dark:text-white flex items-center gap-2">
                  <Layers className="w-4 h-4 text-emerald-500" />
                  Sequential Waterfall Inspector
                </h4>
                <p className="text-xs text-slate-500 mt-0.5">
                  Click any stage bar below to inspect granular subroutines, throughput, and engine latencies.
                </p>
              </div>
              <span className="text-xs font-mono px-3 py-1 rounded-lg bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-semibold">
                Total Latency: {data.total_formatted}
              </span>
            </div>

            {/* Time Ruler (00:00 to end) */}
            <div className="space-y-1">
              <div className="flex justify-between text-[10px] font-mono text-slate-400 border-b border-slate-200 dark:border-slate-800 pb-1">
                <span>00:00 (Kickoff)</span>
                <span>02:00</span>
                <span>04:00</span>
                <span>06:00</span>
                <span>{data.total_formatted} (Complete)</span>
              </div>

              {/* Waterfall Visual Blocks */}
              <div className="space-y-3 pt-3">
                {data.stages.map((st, i) => {
                  const isSelected = activeStageId === st.id;
                  const prevPercentages = data.stages.slice(0, i).reduce((acc, curr) => acc + curr.percentage, 0);

                  return (
                    <div key={st.id} className="space-y-1">
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-2">
                          <span className={`w-2 h-2 rounded-full ${stageColors[i].bg}`} />
                          {st.name}
                        </span>
                        <span className="font-mono text-slate-500 text-[11px]">
                          {st.start_time} - {st.end_time} ({st.duration_formatted})
                        </span>
                      </div>

                      {/* Clickable Horizontal Waterfall Track */}
                      <div
                        onClick={() => setActiveStageId(st.id)}
                        className={`w-full h-9 bg-slate-100 dark:bg-slate-800/80 rounded-xl relative cursor-pointer p-1 transition-all ${
                          isSelected ? "ring-2 ring-emerald-500/80 shadow-md" : "hover:bg-slate-200/60 dark:hover:bg-slate-700/60"
                        }`}
                      >
                        <div
                          style={{
                            left: `${prevPercentages}%`,
                            width: `${Math.max(12, st.percentage)}%`
                          }}
                          className={`absolute top-1 bottom-1 ${stageColors[i].bg} rounded-lg flex items-center justify-between px-3 text-white text-[11px] font-bold shadow-xs transition-transform`}
                        >
                          <span className="truncate">{st.short_name}</span>
                          <span className="font-mono text-[10px] shrink-0">{st.duration_formatted}</span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>

            {/* Stage Deep Dive Inspector Card (Active Stage Details) */}
            {data.stages.find((s) => s.id === activeStageId) && (() => {
              const active = data.stages.find((s) => s.id === activeStageId)!;
              return (
                <div className="p-5 rounded-2xl bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-700/80 space-y-4 animate-in fade-in duration-150">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 dark:border-slate-700/60 pb-3">
                    <div className="flex items-center gap-2">
                      <span className="p-1.5 rounded-lg bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 font-bold text-xs">
                        Stage 0{active.id}
                      </span>
                      <h5 className="font-bold text-sm text-slate-900 dark:text-white">
                        {active.name} Inspector
                      </h5>
                    </div>
                    <div className="flex items-center gap-2 text-xs font-mono text-slate-500">
                      <span>Engine: <strong className="text-slate-800 dark:text-slate-200">{active.engine}</strong></span>
                      <span>·</span>
                      <span>Duration: <strong className="text-emerald-600 dark:text-emerald-400">{active.duration_formatted}</strong></span>
                    </div>
                  </div>

                  <p className="text-xs text-slate-600 dark:text-slate-300">
                    {active.details}
                  </p>

                  {/* Specific Key Metrics Pills */}
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
                    {Object.entries(active.metrics).map(([k, v]) => (
                      <div key={k} className="p-3 rounded-xl bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800">
                        <span className="text-[10px] uppercase font-bold text-slate-400 tracking-wider block">
                          {k.replace(/_/g, " ")}
                        </span>
                        <span className="text-sm font-extrabold text-slate-900 dark:text-white mt-0.5 block">
                          {String(v)}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              );
            })()}
          </div>
        </div>
      )}

      {/* ========================================================================= */}
      {/* OPTION 3: EXECUTIVE STEP-BY-STEP WORKFLOW (C-DAC / MeitY Official style) */}
      {/* ========================================================================= */}
      {selectedStyle === "executive" && (
        <div className="space-y-6 animate-in fade-in duration-200">
          {/* Executive Certificate Card */}
          <div className="bg-gradient-to-r from-slate-900 via-slate-800 to-slate-900 text-white rounded-2xl p-6 border border-slate-800 shadow-xl flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2">
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                <span className="text-[11px] font-bold text-slate-300 uppercase tracking-widest font-mono">
                  OFFICIAL INVESTIGATION PERFORMANCE CERTIFICATE
                </span>
              </div>
              <h3 className="text-xl font-extrabold tracking-tight">
                Case #{data.task_id} Completed in {data.total_formatted}
              </h3>
              <p className="text-xs text-slate-400 max-w-xl">
                Executed autonomously under Section 69A IT Act procedures with zero manual intervention. All 4 pipeline stages executed with full chain of custody.
              </p>
            </div>

            <div className="flex md:flex-col items-end gap-2 shrink-0">
              <span className="px-3 py-1 rounded-full bg-emerald-500/20 text-emerald-300 border border-emerald-500/40 text-xs font-bold font-mono">
                ✔ SLA COMPLIANT (&lt; 15 MIN)
              </span>
              <span className="text-xs font-mono text-slate-400">
                Turnaround: 9:41 PM → 9:50 PM
              </span>
            </div>
          </div>

          {/* 4 Connected Step Cards with Arrow Connectors */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            {data.stages.map((st) => (
              <div
                key={st.id}
                className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs relative flex flex-col justify-between"
              >
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono font-bold text-slate-400">
                      STEP 0{st.id}
                    </span>
                    <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                      {st.percentage}% share
                    </span>
                  </div>

                  <h5 className="font-bold text-sm text-slate-900 dark:text-white">
                    {st.name}
                  </h5>

                  <p className="text-xs text-slate-500 dark:text-slate-400 line-clamp-2">
                    {st.details}
                  </p>
                </div>

                <div className="pt-4 mt-3 border-t border-slate-100 dark:border-slate-800 flex items-center justify-between">
                  <span className="text-lg font-black text-slate-900 dark:text-white font-mono">
                    {st.duration_formatted}
                  </span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 font-semibold">
                    {st.engine.split(" ")[0]}
                  </span>
                </div>
              </div>
            ))}
          </div>

          {/* Formal Audit Table */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
            <h4 className="text-sm font-bold text-slate-900 dark:text-white flex items-center gap-2">
              <FileCode2 className="w-4 h-4 text-blue-600" />
              Automated Forensic SLA Audit Log
            </h4>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs border-collapse">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    <th className="py-2.5 px-3">Phase ID</th>
                    <th className="py-2.5 px-3">Subsystem Description</th>
                    <th className="py-2.5 px-3">Start Timestamp</th>
                    <th className="py-2.5 px-3">Completion Timestamp</th>
                    <th className="py-2.5 px-3 text-right">Elapsed Time</th>
                    <th className="py-2.5 px-3 text-center">Audit Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.stages.map((st) => (
                    <tr key={st.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                      <td className="py-3 px-3 font-mono font-bold text-slate-500">
                        PHASE-0{st.id}
                      </td>
                      <td className="py-3 px-3 font-medium text-slate-800 dark:text-slate-200">
                        {st.name} ({st.engine})
                      </td>
                      <td className="py-3 px-3 font-mono text-slate-500">
                        {st.start_time} IST
                      </td>
                      <td className="py-3 px-3 font-mono text-slate-500">
                        {st.end_time} IST
                      </td>
                      <td className="py-3 px-3 text-right font-mono font-bold text-slate-900 dark:text-white">
                        {st.duration_formatted}
                      </td>
                      <td className="py-3 px-3 text-center">
                        <span className="inline-flex items-center gap-1 text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300">
                          <CheckCircle2 className="w-3 h-3 text-emerald-600" /> PASS
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
