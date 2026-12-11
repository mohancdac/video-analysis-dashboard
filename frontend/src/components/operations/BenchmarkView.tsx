"use client";

import { useState, useEffect } from "react";
import axios from "axios";
import { 
  Play, 
  Square, 
  RefreshCw, 
  FileText, 
  ShieldCheck, 
  CheckCircle2, 
  XCircle, 
  AlertTriangle, 
  Search, 
  Clock, 
  Zap, 
  CreditCard, 
  Building2, 
  Share2, 
  ExternalLink,
  ChevronRight,
  Filter,
  X,
  Check
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { toast } from "sonner";
import { PaginationControls } from "@/components/ui/pagination";

export function BenchmarkView() {
  const [mode, setMode] = useState<"fast_auth" | "cashier_qr" | "full">("fast_auth");
  const [concurrency, setConcurrency] = useState<number>(3);
  const [selectedScope, setSelectedScope] = useState<"5" | "20" | "all" | "custom">("5");
  const [customSite, setCustomSite] = useState<string>("");
  const [selectedSites, setSelectedSites] = useState<string[]>([]);
  const [availableSeeds, setAvailableSeeds] = useState<Array<{ name: string; url: string }>>([]);

  const [statusData, setStatusData] = useState<any>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [isStopping, setIsStopping] = useState(false);
  const [tableFilter, setTableFilter] = useState<"all" | "success" | "failed" | "no_payment">("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [benchPage, setBenchPage] = useState(1);
  const [benchPageSize, setBenchPageSize] = useState(25);

  // Load available seed accounts on mount
  useEffect(() => {
    const fetchSeeds = async () => {
      try {
        const res = await axios.get("/api/seeds");
        if (res.data?.seeds) {
          setAvailableSeeds(res.data.seeds);
        }
      } catch (err) {
        console.error("Failed to load seed accounts:", err);
      }
    };
    fetchSeeds();
  }, []);

  // Poll benchmark status
  useEffect(() => {
    let interval: NodeJS.Timeout;
    const fetchStatus = async () => {
      try {
        const res = await axios.get("/api/benchmark/status");
        setStatusData(res.data);
      } catch (err) {
        console.error("Failed to fetch benchmark status:", err);
      }
    };

    fetchStatus();
    interval = setInterval(() => {
      fetchStatus();
    }, 2000);

    return () => clearInterval(interval);
  }, []);

  const handleStart = async () => {
    setIsStarting(true);
    try {
      let limit: number | undefined = undefined;
      let site: string | undefined = undefined;

      if (selectedScope === "5") limit = 5;
      else if (selectedScope === "20") limit = 20;
      else if (selectedScope === "all") limit = undefined;
      else if (selectedScope === "custom") {
        const combined = [...selectedSites];
        if (customSite.trim() && !combined.includes(customSite.trim())) {
          combined.push(customSite.trim());
        }
        if (combined.length > 0) {
          site = combined.join(",");
        } else {
          toast.error("Please enter or select at least one website to benchmark.");
          setIsStarting(false);
          return;
        }
      }

      const res = await axios.post("/api/benchmark/start", {
        mode,
        limit,
        site,
        concurrency
      });

      if (res.data?.status === "started") {
        toast.success(`Benchmark started! Evaluating ${res.data.total_accounts} accounts.`);
      } else if (res.data?.status === "already_running") {
        toast.info("A benchmark is already running.");
      } else if (res.data?.status === "error") {
        toast.error(res.data?.message || "Failed to start benchmark.");
      }
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "Failed to start benchmark.");
    } finally {
      setIsStarting(false);
    }
  };

  const handleStop = async () => {
    setIsStopping(true);
    try {
      const res = await axios.post("/api/benchmark/stop");
      if (res.data?.status === "stopped") {
        toast.warning("Benchmark run stopped.");
      }
    } catch (err: any) {
      toast.error("Failed to stop benchmark.");
    } finally {
      setIsStopping(false);
    }
  };

  const isRunning = statusData?.status === "RUNNING";
  const results = statusData?.results || [];

  // Filtered results
  const filteredResults = results.filter((r: any) => {
    const matchesSearch = 
      (r.name || "").toLowerCase().includes(searchQuery.toLowerCase()) ||
      (r.domain || "").toLowerCase().includes(searchQuery.toLowerCase());

    if (!matchesSearch) return false;

    if (tableFilter === "success") return r.login_status === "SUCCESS";
    if (tableFilter === "failed") return r.login_status === "FAILED" || r.login_status === "UNREACHABLE";
    if (tableFilter === "no_payment") return !r.qr_detected;
    return true;
  });

  const formatMinSec = (seconds: number) => {
    const mins = Math.floor(seconds / 60);
    const secs = seconds % 60;
    return `${mins}m ${secs < 10 ? "0" : ""}${secs}s`;
  };

  return (
    <div className="space-y-6">
      {/* Header Banner */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-4 bg-gradient-to-r from-slate-900 via-indigo-950 to-slate-900 border border-slate-800 p-6 rounded-2xl text-white shadow-xl">
        <div className="space-y-1 min-w-0">
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <span className="flex h-3 w-3 relative">
              <span className={`animate-ping absolute inline-flex h-full w-full rounded-full opacity-75 ${isRunning ? "bg-emerald-400" : "bg-slate-400"}`}></span>
              <span className={`relative inline-flex rounded-full h-3 w-3 ${isRunning ? "bg-emerald-500" : "bg-slate-500"}`}></span>
            </span>
            <Badge variant="outline" className="text-cyan-400 border-cyan-800 bg-cyan-950/40 text-[10px] tracking-wider uppercase">
              Analysis Quality & Regression Suite
            </Badge>
          </div>
          <h1 className="text-2xl font-bold tracking-tight text-white flex items-center gap-2">
            🧪 Seed Account Automated Benchmark
          </h1>
          <p className="text-sm text-slate-400 max-w-2xl">
            Test and evaluate crawler robustness across seeded accounts. Measures Login Success, 
            Dynamic UPI QR / Payment extraction, Company/License scraping, and Social footprint after every code change.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          {isRunning ? (
            <Button 
              onClick={handleStop}
              disabled={isStopping}
              variant="destructive"
              className="gap-2 font-semibold shadow-lg"
            >
              <Square size={16} />
              Stop Benchmark
            </Button>
          ) : (
            <Button 
              onClick={handleStart}
              disabled={isStarting}
              className="bg-emerald-600 hover:bg-emerald-500 text-white gap-2 font-bold shadow-lg shadow-emerald-950/40"
            >
              <Play size={16} />
              Run Benchmark
            </Button>
          )}

          <a 
            href="/api/benchmark/report/html" 
            target="_blank" 
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs font-semibold border border-slate-700 transition-colors"
          >
            <FileText size={14} />
            HTML Scorecard
          </a>
        </div>
      </div>

      {/* Control Configuration Card */}
      <Card className="border-slate-200 dark:border-slate-800 shadow-sm">
        <CardHeader className="pb-3">
          <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100 flex items-center gap-2">
            <Filter size={16} className="text-indigo-500" />
            Execution Profiles & Scope Settings
          </CardTitle>
          <CardDescription className="text-xs">
            Configure evaluation depth, target scope, and concurrent headless browser workers.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {/* 1. Mode Selector */}
            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-300">
                1. Test Depth Mode
              </label>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => setMode("fast_auth")}
                  className={`p-2.5 rounded-lg border text-left transition-all text-xs ${
                    mode === "fast_auth"
                      ? "border-emerald-500 bg-emerald-50/50 dark:bg-emerald-950/20 text-emerald-900 dark:text-emerald-300 font-bold shadow-sm"
                      : "border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800"
                  }`}
                >
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <Zap size={14} className="text-emerald-500" />
                    <span>Fast Auth (~10s)</span>
                  </div>
                  <p className="text-[10px] text-slate-500 font-normal leading-tight">
                    Login + ALTCHA + Legal + Socials
                  </p>
                </button>

                <button
                  type="button"
                  onClick={() => setMode("cashier_qr")}
                  className={`p-2.5 rounded-lg border text-left transition-all text-xs ${
                    mode === "cashier_qr"
                      ? "border-cyan-500 bg-cyan-50/50 dark:bg-cyan-950/20 text-cyan-900 dark:text-cyan-300 font-bold shadow-sm"
                      : "border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-400 hover:bg-slate-50 dark:hover:bg-slate-800"
                  }`}
                >
                  <div className="flex items-center gap-1.5 mb-0.5">
                    <CreditCard size={14} className="text-cyan-500" />
                    <span>Auth + Cashier (~18s)</span>
                  </div>
                  <p className="text-[10px] text-slate-500 font-normal leading-tight">
                    Plus Deposit Modal & QR Extraction
                  </p>
                </button>
              </div>
            </div>

            {/* 2. Target Scope Presets */}
            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-300">
                2. Target Account Scope
              </label>
              <div className="flex flex-wrap gap-1.5">
                {[
                  { id: "5", label: "⚡ Top 5 (Smoke)" },
                  { id: "20", label: "🎯 Top 20 (Critical)" },
                  { id: "all", label: "🚀 All 130+ Accounts" },
                  { id: "custom", label: "🔍 Specific Site" }
                ].map((s) => (
                  <button
                    key={s.id}
                    type="button"
                    onClick={() => setSelectedScope(s.id as any)}
                    className={`px-3 py-1.5 rounded-md text-xs font-semibold transition-all ${
                      selectedScope === s.id
                        ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm"
                        : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 hover:bg-slate-200"
                    }`}
                  >
                    {s.label}
                  </button>
                ))}
              </div>

              {selectedScope === "custom" && (
                <div className="pt-2 space-y-2.5 bg-slate-50 dark:bg-slate-900/60 p-3 rounded-lg border border-slate-200 dark:border-slate-800">
                  {/* Search / Select input with autocomplete datalist */}
                  <div className="space-y-1">
                    <label className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                      Search or select platform from all {availableSeeds.length || 131} seeded accounts:
                    </label>
                    <div className="flex gap-2">
                      <div className="relative flex-1">
                        <input
                          type="text"
                          list="seed-platform-options"
                          placeholder="Type site name or domain (e.g. puntit, indoplay, cricway)..."
                          value={customSite}
                          onChange={(e) => setCustomSite(e.target.value)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" && customSite.trim()) {
                              e.preventDefault();
                              if (!selectedSites.includes(customSite.trim())) {
                                setSelectedSites([...selectedSites, customSite.trim()]);
                                setCustomSite("");
                              }
                            }
                          }}
                          className="w-full text-xs px-3 py-2 border border-slate-300 dark:border-slate-700 rounded-md bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-indigo-500"
                        />
                        <datalist id="seed-platform-options">
                          {availableSeeds.map((seed, idx) => (
                            <option key={idx} value={seed.name}>
                              {seed.url}
                            </option>
                          ))}
                        </datalist>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          if (customSite.trim() && !selectedSites.includes(customSite.trim())) {
                            setSelectedSites([...selectedSites, customSite.trim()]);
                            setCustomSite("");
                          }
                        }}
                        className="px-3.5 py-2 bg-indigo-600 hover:bg-indigo-500 text-white rounded-md text-xs font-bold shadow-sm transition-colors"
                      >
                        + Add Target
                      </button>
                    </div>
                  </div>

                  {/* Selected target badges */}
                  {selectedSites.length > 0 && (
                    <div className="space-y-1">
                      <div className="flex items-center justify-between text-[11px] text-slate-500">
                        <span>Selected Target Platforms ({selectedSites.length}):</span>
                        <button
                          type="button"
                          onClick={() => setSelectedSites([])}
                          className="text-[10px] text-red-500 hover:text-red-400 underline font-medium"
                        >
                          Clear Selection
                        </button>
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {selectedSites.map((s, idx) => (
                          <span
                            key={idx}
                            className="inline-flex items-center gap-1.5 px-2.5 py-1 bg-indigo-100 dark:bg-indigo-950/80 border border-indigo-300 dark:border-indigo-700 text-indigo-900 dark:text-indigo-200 rounded-md text-xs font-semibold shadow-sm"
                          >
                            <span>{s}</span>
                            <button
                              type="button"
                              onClick={() => setSelectedSites(selectedSites.filter((item) => item !== s))}
                              className="text-indigo-500 hover:text-red-500 transition-colors"
                            >
                              <X size={13} />
                            </button>
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Quick Pick Popular Targets */}
                  <div className="pt-1">
                    <span className="text-[10px] text-slate-500 font-semibold block mb-1">
                      Quick Pick Common Edge-Case Targets:
                    </span>
                    <div className="flex flex-wrap gap-1">
                      {["Puntit", "Indoplay", "Cricway", "Tashan", "Dluwin", "K777"].map((quick) => {
                        const isSelected = selectedSites.includes(quick);
                        return (
                          <button
                            key={quick}
                            type="button"
                            onClick={() => {
                              if (isSelected) {
                                setSelectedSites(selectedSites.filter((s) => s !== quick));
                              } else {
                                setSelectedSites([...selectedSites, quick]);
                              }
                            }}
                            className={`px-2 py-0.5 rounded text-[11px] font-medium border transition-colors ${
                              isSelected
                                ? "bg-indigo-600 text-white border-indigo-500 shadow-sm"
                                : "bg-white dark:bg-slate-800 text-slate-700 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100 dark:hover:bg-slate-700"
                            }`}
                          >
                            {isSelected ? `✓ ${quick}` : `+ ${quick}`}
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </div>
              )}
            </div>

            {/* 3. Concurrency Workers */}
            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-300">
                3. Parallel Workers (Concurrency)
              </label>
              <div className="flex items-center gap-3 pt-1">
                {[1, 2, 3, 4].map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setConcurrency(c)}
                    className={`w-10 h-8 rounded-lg text-xs font-bold border transition-all ${
                      concurrency === c
                        ? "border-indigo-600 bg-indigo-600 text-white shadow-sm"
                        : "border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 hover:bg-slate-50"
                    }`}
                  >
                    {c}x
                  </button>
                ))}
                <span className="text-[11px] text-slate-500">
                  {concurrency === 4 ? "Maximum speed (Multi-core)" : "Moderate CPU usage"}
                </span>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Live Running Progress Card */}
      {isRunning && (
        <Card className="border-indigo-300 dark:border-indigo-900 bg-indigo-50/40 dark:bg-indigo-950/20 shadow-md">
          <CardContent className="p-5 space-y-4">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <RefreshCw size={18} className="animate-spin text-indigo-600 dark:text-indigo-400" />
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                    Evaluating Seed Accounts ({statusData?.completed_count} / {statusData?.total_count} Completed)
                  </h3>
                  <p className="text-xs text-slate-500">
                    Active browser threads are testing authentication, solvers, and cashier flows.
                  </p>
                </div>
              </div>

              <div className="flex items-center gap-4 text-xs">
                <div className="flex items-center gap-1.5 text-slate-600 dark:text-slate-400">
                  <Clock size={14} className="text-indigo-500" />
                  <span>Elapsed: <strong>{formatMinSec(statusData?.elapsed_seconds || 0)}</strong></span>
                </div>
                <div className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-400 font-semibold bg-emerald-50 dark:bg-emerald-950/40 px-2.5 py-1 rounded-md border border-emerald-200 dark:border-emerald-800">
                  <span>Estimated Time Remaining (ETA): <strong>{formatMinSec(statusData?.eta_seconds || 0)}</strong></span>
                </div>
              </div>
            </div>

            <div className="space-y-1.5">
              <div className="flex justify-between text-xs font-semibold text-slate-700 dark:text-slate-300">
                <span>Overall Progress</span>
                <span>{statusData?.progress_pct}%</span>
              </div>
              <Progress value={statusData?.progress_pct || 0} className="h-2.5 bg-slate-200 dark:bg-slate-800" />
            </div>

            {statusData?.active_sites?.length > 0 && (
              <div className="flex flex-wrap items-center gap-2 pt-1">
                <span className="text-xs font-semibold text-slate-500">Currently Evaluating:</span>
                {statusData.active_sites.map((site: string, idx: number) => (
                  <Badge key={idx} variant="outline" className="bg-white dark:bg-slate-900 border-indigo-300 text-indigo-700 dark:text-indigo-300 text-xs py-0.5">
                    🌐 {site}
                  </Badge>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* KPI Metrics Scorecards */}
      {results.length > 0 && (
        <div className="grid grid-cols-2 sm:grid-cols-2 md:grid-cols-4 gap-4">
          <Card className="border-slate-200 dark:border-slate-800 shadow-sm bg-gradient-to-br from-white to-slate-50/50 dark:from-slate-900 dark:to-slate-900/50">
            <CardContent className="p-4 space-y-1">
              <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
                <span>1. Login Success</span>
                <ShieldCheck size={16} className="text-emerald-500" />
              </div>
              <div className="text-2xl font-black text-emerald-600 dark:text-emerald-400">
                {statusData?.kpis?.effective_logins} / {results.length}
              </div>
              <div className="text-[11px] text-slate-500 flex items-center gap-1">
                <span>{Math.round(((statusData?.kpis?.effective_logins || 0) / results.length) * 100)}% Pass Rate</span>
                <span>({statusData?.kpis?.login_success} full + {statusData?.kpis?.otp_required} OTP)</span>
              </div>
            </CardContent>
          </Card>

          <Card className="border-slate-200 dark:border-slate-800 shadow-sm bg-gradient-to-br from-white to-slate-50/50 dark:from-slate-900 dark:to-slate-900/50">
            <CardContent className="p-4 space-y-1">
              <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
                <span>2. Payment / QR Detected</span>
                <CreditCard size={16} className="text-cyan-500" />
              </div>
              <div className="text-2xl font-black text-cyan-600 dark:text-cyan-400">
                {statusData?.kpis?.qr_detected} / {results.length}
              </div>
              <div className="text-[11px] text-slate-500">
                {Math.round(((statusData?.kpis?.qr_detected || 0) / results.length) * 100)}% Cashier discovery rate
              </div>
            </CardContent>
          </Card>

          <Card className="border-slate-200 dark:border-slate-800 shadow-sm bg-gradient-to-br from-white to-slate-50/50 dark:from-slate-900 dark:to-slate-900/50">
            <CardContent className="p-4 space-y-1">
              <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
                <span>3. Company & License</span>
                <Building2 size={16} className="text-purple-500" />
              </div>
              <div className="text-2xl font-black text-purple-600 dark:text-purple-400">
                {statusData?.kpis?.company_detected} / {results.length}
              </div>
              <div className="text-[11px] text-slate-500">
                {Math.round(((statusData?.kpis?.company_detected || 0) / results.length) * 100)}% Operating entities scraped
              </div>
            </CardContent>
          </Card>

          <Card className="border-slate-200 dark:border-slate-800 shadow-sm bg-gradient-to-br from-white to-slate-50/50 dark:from-slate-900 dark:to-slate-900/50">
            <CardContent className="p-4 space-y-1">
              <div className="flex items-center justify-between text-slate-500 text-xs font-semibold">
                <span>4. Social Support</span>
                <Share2 size={16} className="text-amber-500" />
              </div>
              <div className="text-2xl font-black text-amber-600 dark:text-amber-400">
                {statusData?.kpis?.social_detected} / {results.length}
              </div>
              <div className="text-[11px] text-slate-500">
                {Math.round(((statusData?.kpis?.social_detected || 0) / results.length) * 100)}% Telegram/WhatsApp found
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      {/* Detailed Per-Site Results Table */}
      <Card className="border-slate-200 dark:border-slate-800 shadow-sm">
        <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div>
              <CardTitle className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Evaluated Target Platforms ({filteredResults.length} / {results.length})
              </CardTitle>
              <CardDescription className="text-xs">
                Real-time site-by-site status showing exact authentication state and extracted analysis data.
              </CardDescription>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {/* Table Quick Filters */}
              <div className="flex items-center bg-slate-100 dark:bg-slate-800 p-1 rounded-lg text-xs">
                <button
                  type="button"
                  onClick={() => setTableFilter("all")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    tableFilter === "all" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs" : "text-slate-500"
                  }`}
                >
                  All ({results.length})
                </button>
                <button
                  type="button"
                  onClick={() => setTableFilter("success")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    tableFilter === "success" ? "bg-white dark:bg-slate-700 text-emerald-600 font-bold shadow-xs" : "text-slate-500"
                  }`}
                >
                  Success
                </button>
                <button
                  type="button"
                  onClick={() => setTableFilter("failed")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    tableFilter === "failed" ? "bg-white dark:bg-slate-700 text-red-600 font-bold shadow-xs" : "text-slate-500"
                  }`}
                >
                  Failed
                </button>
                <button
                  type="button"
                  onClick={() => setTableFilter("no_payment")}
                  className={`px-2.5 py-1 rounded-md font-medium transition-colors ${
                    tableFilter === "no_payment" ? "bg-white dark:bg-slate-700 text-cyan-600 font-bold shadow-xs" : "text-slate-500"
                  }`}
                >
                  No QR/VPA
                </button>
              </div>

              {/* Search input */}
              <div className="relative">
                <Search size={14} className="absolute left-2.5 top-2.5 text-slate-400" />
                <input
                  type="text"
                  placeholder="Filter domain..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100"
                />
              </div>
            </div>
          </div>
        </CardHeader>

        <CardContent className="p-0">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse">
              <thead className="bg-slate-50 dark:bg-slate-900/60 text-slate-500 border-b border-slate-200 dark:border-slate-800 uppercase text-[10px] tracking-wider">
                <tr>
                  <th className="py-2.5 px-4 font-bold">#</th>
                  <th className="py-2.5 px-4 font-bold">Target Platform</th>
                  <th className="py-2.5 px-4 font-bold">Authentication</th>
                  <th className="py-2.5 px-4 font-bold">Payment / QR</th>
                  <th className="py-2.5 px-4 font-bold">Company / License</th>
                  <th className="py-2.5 px-4 font-bold">Social Channels</th>
                  <th className="py-2.5 px-4 font-bold">APK</th>
                  <th className="py-2.5 px-4 font-bold">Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {filteredResults.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="text-center py-10 text-slate-400 text-xs">
                      {results.length === 0 ? "No benchmark results yet. Select a scope above and click 'Run Benchmark'." : "No sites match the current filter."}
                    </td>
                  </tr>
                ) : (() => {
                  const bTotalPages = Math.max(1, Math.ceil(filteredResults.length / benchPageSize));
                  const bSafePage = Math.min(benchPage, bTotalPages);
                  const pagedResults = filteredResults.slice(
                    (bSafePage - 1) * benchPageSize,
                    bSafePage * benchPageSize
                  );
                  return pagedResults.map((r: any) => {
                    const isSuccess = r.login_status === "SUCCESS";
                    const isOtp = r.login_status === "OTP_REQUIRED";

                    return (
                      <tr key={r.row_id} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors">
                        <td className="py-3 px-4 text-slate-400 font-mono">#{r.row_id}</td>
                        <td className="py-3 px-4">
                          <div className="font-bold text-slate-900 dark:text-slate-100">{r.name}</div>
                          <div className="text-[11px] text-slate-400 font-mono flex items-center gap-1">
                            <span>{r.domain}</span>
                            <a href={r.url} target="_blank" rel="noreferrer" className="text-slate-400 hover:text-slate-600">
                              <ExternalLink size={10} />
                            </a>
                          </div>
                        </td>

                        {/* Login status */}
                        <td className="py-3 px-4">
                          {isSuccess ? (
                            <div className="flex items-center gap-1.5 text-emerald-600 font-bold">
                              <CheckCircle2 size={14} />
                              <span>SUCCESS</span>
                            </div>
                          ) : isOtp ? (
                            <div className="flex items-center gap-1.5 text-amber-600 font-bold">
                              <AlertTriangle size={14} />
                              <span>OTP REQUIRED</span>
                            </div>
                          ) : (
                            <div className="flex items-center gap-1.5 text-red-600 font-bold">
                              <XCircle size={14} />
                              <span>{r.login_status}</span>
                            </div>
                          )}
                          <div className="text-[10px] text-slate-500 mt-0.5 max-w-xs truncate" title={r.login_detail}>
                            {r.login_detail || "No details"}
                          </div>
                        </td>

                        {/* Payment QR */}
                        <td className="py-3 px-4">
                          {r.qr_detected ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-cyan-50 dark:bg-cyan-950/40 text-cyan-700 dark:text-cyan-300 border border-cyan-200 dark:border-cyan-800">
                              YES
                            </span>
                          ) : (
                            <span className="text-slate-400 font-semibold">—</span>
                          )}
                          <div className="text-[10px] text-slate-500 mt-0.5 truncate max-w-[140px]" title={r.payment_detail}>
                            {r.payment_detail}
                          </div>
                        </td>

                        {/* Company / License */}
                        <td className="py-3 px-4">
                          {r.company_detected ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-purple-50 dark:bg-purple-950/40 text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-800">
                              SCRAPED
                            </span>
                          ) : (
                            <span className="text-slate-400 font-semibold">—</span>
                          )}
                          <div className="text-[10px] text-slate-500 mt-0.5 truncate max-w-[150px]" title={r.company_detail}>
                            {r.company_detail}
                          </div>
                        </td>

                        {/* Social channels */}
                        <td className="py-3 px-4">
                          {r.social_detected ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-amber-50 dark:bg-amber-950/40 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                              {r.social_count} LINKS
                            </span>
                          ) : (
                            <span className="text-slate-400 font-semibold">—</span>
                          )}
                          <div className="text-[10px] text-slate-500 mt-0.5 truncate max-w-[140px]" title={r.social_detail}>
                            {r.social_detail}
                          </div>
                        </td>

                        {/* APK */}
                        <td className="py-3 px-4">
                          {r.apk_detected ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-bold bg-pink-50 dark:bg-pink-950/40 text-pink-700 dark:text-pink-300 border border-pink-200 dark:border-pink-800">
                              APK
                            </span>
                          ) : (
                            <span className="text-slate-400 font-semibold">—</span>
                          )}
                        </td>

                        {/* Duration */}
                        <td className="py-3 px-4 text-slate-500 font-mono text-[11px]">
                          {r.duration_sec}s
                        </td>
                      </tr>
                    );
                  });
                })()}
              </tbody>
            </table>
          </div>
          {filteredResults.length > 0 && (
            <div className="px-4 pb-3">
              <PaginationControls
                currentPage={Math.min(benchPage, Math.max(1, Math.ceil(filteredResults.length / benchPageSize)))}
                totalItems={filteredResults.length}
                pageSize={benchPageSize}
                onPageChange={setBenchPage}
                onPageSizeChange={(s) => { setBenchPageSize(s); setBenchPage(1); }}
                pageSizeOptions={[10, 25, 50]}
                itemLabel="sites"
              />
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
