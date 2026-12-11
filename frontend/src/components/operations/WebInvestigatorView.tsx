"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { 
  Globe, 
  Bot, 
  Loader2, 
  RefreshCw, 
  FileText, 
  CheckCircle2, 
  AlertCircle, 
  Search, 
  ExternalLink, 
  ShieldCheck, 
  Key, 
  Play, 
  Cookie, 
  Upload, 
  Trash2, 
  X, 
  FileCode,
  Layers,
  Zap,
  BarChart3,
  Sparkles,
  ArrowRight
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";
import { cn } from "@/lib/utils";
import { PaginationControls } from "@/components/ui/pagination";

export function WebInvestigatorView() {
  const router = useRouter();
  const { currentUser } = useAuth();
  const [crawlMode, setCrawlMode] = useState<"single" | "batch" | "sync">("single");

  // Single URL state
  const [url, setUrl] = useState("");
  const [duration, setDuration] = useState(50);
  const [isCrawling, setIsCrawling] = useState(false);

  // YouTube Cookies state
  const [ytCookies, setYtCookies] = useState<{
    has_cookies: boolean;
    source: string | null;
    size_bytes: number;
    last_modified: string | null;
  }>({ has_cookies: false, source: null, size_bytes: 0, last_modified: null });
  const [showCookieModal, setShowCookieModal] = useState(false);
  const [cookieText, setCookieText] = useState("");
  const [isSavingCookies, setIsSavingCookies] = useState(false);
  const [cookieUploadTab, setCookieUploadTab] = useState<"paste" | "upload">("paste");

  const fetchCookieStatus = async () => {
    try {
      const res = await axios.get("/api/youtube/cookies/status");
      if (res.data) setYtCookies(res.data);
    } catch (err) {
      console.error("Failed to fetch cookie status:", err);
    }
  };

  // Sheet Sync state
  const [sheetUrl, setSheetUrl] = useState("");
  const [isSyncing, setIsSyncing] = useState(false);
  const [syncStatus, setSyncStatus] = useState<string | null>(null);

  // Seed Directory state
  const [seeds, setSeeds] = useState<any[]>([]);
  const [isLoadingSeeds, setIsLoadingSeeds] = useState(false);
  const [seedSearch, setSeedSearch] = useState("");
  const [seedFilter, setSeedFilter] = useState<"all" | "otp" | "mobile" | "username">("all");
  const [syncConfig, setSyncConfig] = useState<any>(null);
  const [seedPage, setSeedPage] = useState(1);
  const [seedPageSize, setSeedPageSize] = useState(25);

  useEffect(() => {
    setSeedPage(1);
  }, [seedSearch, seedFilter, seedPageSize]);

  const fetchSyncStatus = async () => {
    try {
      const res = await axios.get("/api/seeds/sync-status");
      if (res.data) {
        setSyncConfig(res.data);
        if (res.data.sheet_url) {
          setSheetUrl((prev) => prev || res.data.sheet_url);
        }
      }
    } catch (err) {
      console.error("Failed to fetch sheet sync status:", err);
    }
  };

  // Batch state
  const [complaintId, setComplaintId] = useState("");
  const [batchUrls, setBatchUrls] = useState("");
  const [isBatchCrawling, setIsBatchCrawling] = useState(false);

  const fetchSeeds = async () => {
    setIsLoadingSeeds(true);
    try {
      const res = await axios.get("/api/seeds");
      if (res.data?.seeds) {
        setSeeds(res.data.seeds);
      }
    } catch (err) {
      console.error("Failed to fetch seed accounts:", err);
    } finally {
      setIsLoadingSeeds(false);
    }
  };

  useEffect(() => {
    fetchCookieStatus();
    fetchSeeds();
    fetchSyncStatus();
  }, []);

  useEffect(() => {
    if (crawlMode === "sync") {
      fetchSeeds();
      fetchSyncStatus();
    }
  }, [crawlMode]);

  const handleSaveCookies = async () => {
    if (!cookieText.trim()) {
      toast.error("Please paste cookies.txt content.");
      return;
    }
    setIsSavingCookies(true);
    try {
      const res = await axios.post("/api/youtube/cookies/upload", { content: cookieText });
      toast.success(res.data.message || "Cookies saved successfully!");
      setCookieText("");
      setShowCookieModal(false);
      fetchCookieStatus();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "Failed to save cookies.");
    } finally {
      setIsSavingCookies(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    setIsSavingCookies(true);
    try {
      const res = await axios.post("/api/youtube/cookies/upload", formData);
      toast.success(res.data.message || "cookies.txt uploaded successfully!");
      setShowCookieModal(false);
      fetchCookieStatus();
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "Failed to upload cookies file.");
    } finally {
      setIsSavingCookies(false);
    }
  };

  const handleRemoveCookies = async () => {
    try {
      await axios.delete("/api/youtube/cookies");
      toast.success("YouTube cookies removed.");
      fetchCookieStatus();
    } catch (err) {
      toast.error("Failed to remove cookies.");
    }
  };

  const handleStartCrawl = async () => {
    if (!url) {
      toast.error("Please enter a Target Website URL.");
      return;
    }
    setIsCrawling(true);
    try {
      const res = await axios.post("/api/crawl", {
        url,
        duration: Number(duration),
        investigator_name: currentUser?.name || "Satyam",
        investigator_username: currentUser?.username || "satyam"
      });
      const taskId = res.data.task_id;
      toast.success(`Autonomous crawl started! Task #${taskId}`);
      router.push(`/?task=${taskId}`);
    } catch (err: any) {
      console.error(err);
      toast.error(err.response?.data?.detail || "Failed to start autonomous crawl.");
    } finally {
      setIsCrawling(false);
    }
  };

  const handleSyncSheet = async () => {
    if (!sheetUrl) {
      toast.error("Please enter a Google Sheet Share URL.");
      return;
    }
    setIsSyncing(true);
    try {
      const res = await axios.post("/api/seeds/sync-google-sheet", { sheet_url: sheetUrl });
      if (res.data.success) {
        setSyncStatus(res.data.message || "Credentials synced successfully");
        toast.success("Credentials synced successfully!");
        fetchSeeds();
        fetchSyncStatus();
      } else {
        setSyncStatus(res.data.message || "Sync failed");
        toast.error("Sync failed.");
      }
    } catch (err: any) {
      console.error(err);
      setSyncStatus(err.message || "Failed to sync credentials");
      toast.error("Failed to sync credentials.");
    } finally {
      setIsSyncing(false);
    }
  };

  const handleStartBatch = async () => {
    if (!complaintId || !batchUrls.trim()) {
      toast.error("Please provide both a Complaint Number and URLs.");
      return;
    }
    const urlList = batchUrls.split("\n").map((u) => u.trim()).filter(Boolean);
    if (urlList.length === 0) {
      toast.error("Please enter at least one valid URL.");
      return;
    }

    setIsBatchCrawling(true);
    try {
      const res = await axios.post("/api/crawl_batch", {
        complaint_id: complaintId,
        urls: urlList,
        investigator_name: currentUser?.name || "Satyam",
        investigator_username: currentUser?.username || "satyam"
      });
      toast.success(`Batch Queued: ${urlList.length} URLs under Complaint ${complaintId}`);
      setBatchUrls("");
      setComplaintId("");
    } catch (err: any) {
      console.error(err);
      toast.error("Failed to queue batch crawl.");
    } finally {
      setIsBatchCrawling(false);
    }
  };

  const handleLaunchSeedUrl = (seedUrl: string) => {
    setUrl(seedUrl);
    setCrawlMode("single");
    toast.info(`Selected seed target URL. Click "Start Investigation" to launch.`);
  };

  const filteredSeeds = seeds.filter((s) => {
    const q = seedSearch.toLowerCase().trim();
    const matchesSearch =
      !q ||
      s.name.toLowerCase().includes(q) ||
      s.url.toLowerCase().includes(q) ||
      s.username.toLowerCase().includes(q) ||
      s.mobile.toLowerCase().includes(q) ||
      s.email.toLowerCase().includes(q);

    if (!matchesSearch) return false;
    if (seedFilter === "otp") return s.otp?.toLowerCase().startsWith("y");
    if (seedFilter === "mobile") return Boolean(s.mobile && s.mobile !== "N/A");
    if (seedFilter === "username") return Boolean(s.username && s.username !== "N/A");
    return true;
  });

  const seedTotalPages = Math.max(1, Math.ceil(filteredSeeds.length / seedPageSize));
  const safeSeedPage = Math.min(seedPage, seedTotalPages);
  const paginatedSeeds = filteredSeeds.slice(
    (safeSeedPage - 1) * seedPageSize,
    safeSeedPage * seedPageSize
  );

  return (
    <div className={cn("relative mx-auto py-4 space-y-6 font-sans transition-all duration-200", crawlMode === "sync" ? "max-w-6xl w-full" : "max-w-2xl w-full")}>
      {/* Subtle ambient hero glow */}
      <div className="pointer-events-none absolute -top-10 left-1/2 -translate-x-1/2 w-[520px] h-[220px] rounded-full bg-gradient-to-tr from-blue-500/10 via-indigo-500/10 to-violet-500/10 blur-3xl -z-10" />

      <div className="text-center space-y-3 pt-1">
        <div className="inline-flex items-center justify-center w-12 h-12 rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-700 text-white shadow-lg shadow-blue-600/25 ring-4 ring-blue-500/10 mb-0.5">
          <Globe className="w-6 h-6 text-white" />
        </div>
        <div className="space-y-1.5">
          <h2 className="text-2xl sm:text-[28px] font-extrabold tracking-tight text-slate-900 dark:text-white">
            Web Gaming App Analysis
          </h2>
          <p className="text-xs sm:text-[13px] text-slate-500 dark:text-slate-400 max-w-xl mx-auto font-normal leading-relaxed">
            Stealth headless browser recording with automatic splash screen bypass and autonomous navigation.
          </p>
        </div>
        <div>
          <span className="inline-flex items-center gap-2 px-3.5 py-1 rounded-full bg-white/90 dark:bg-slate-800/80 border border-slate-200/80 dark:border-slate-700/80 text-xs text-slate-600 dark:text-slate-300 font-medium shadow-2xs">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <span>Investigator on Duty: <strong className="text-slate-900 dark:text-white font-semibold">{currentUser?.name || "Satyam"}</strong></span>
            <span className="text-[11px] text-slate-400 font-mono">(@{currentUser?.username || "satyam"})</span>
          </span>
        </div>
      </div>

      <div className="sticky top-0 z-20 py-1.5 flex justify-center">
        <div className="inline-flex p-1 bg-slate-200/75 dark:bg-slate-900/90 backdrop-blur-md rounded-xl border border-slate-200/90 dark:border-slate-800 shadow-inner gap-1">
          <button
            type="button"
            onClick={() => setCrawlMode("single")}
            className={`py-2 px-4 text-xs font-semibold rounded-lg transition-all flex items-center justify-center gap-1.5 whitespace-nowrap cursor-pointer ${
              crawlMode === "single"
                ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs border border-slate-200/60 dark:border-slate-700"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-white/50 dark:hover:bg-slate-800/50"
            }`}
          >
            <Globe className="w-3.5 h-3.5 shrink-0 text-blue-600 dark:text-blue-400" />
            <span>Single URL</span>
          </button>
          <button
            type="button"
            onClick={() => setCrawlMode("batch")}
            className={`py-2 px-4 text-xs font-semibold rounded-lg transition-all flex items-center justify-center gap-1.5 whitespace-nowrap cursor-pointer ${
              crawlMode === "batch"
                ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs border border-slate-200/60 dark:border-slate-700"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-white/50 dark:hover:bg-slate-800/50"
            }`}
          >
            <Zap className="w-3.5 h-3.5 shrink-0 text-amber-500" />
            <span>Batch Processing</span>
          </button>
          <button
            type="button"
            onClick={() => setCrawlMode("sync")}
            className={`py-2 px-4 text-xs font-semibold rounded-lg transition-all flex items-center justify-center gap-1.5 whitespace-nowrap cursor-pointer ${
              crawlMode === "sync"
                ? "bg-white dark:bg-slate-800 text-slate-900 dark:text-white shadow-xs border border-slate-200/60 dark:border-slate-700"
                : "text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-white hover:bg-white/50 dark:hover:bg-slate-800/50"
            }`}
          >
            <Layers className="w-3.5 h-3.5 shrink-0 text-indigo-500" />
            <span>Seed Sync &amp; Directory</span>
          </button>
        </div>
      </div>

      {crawlMode === "single" && (
        <div className="space-y-4 max-w-2xl mx-auto">
          <Card className="overflow-hidden border-slate-200/90 dark:border-slate-800 shadow-[0_8px_30px_rgba(15,23,42,0.05)] dark:shadow-none rounded-2xl bg-white dark:bg-slate-900">
            <div className="h-1 w-full bg-gradient-to-r from-blue-600 via-indigo-500 to-violet-500" />
            <CardContent className="p-6 space-y-5">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-semibold text-slate-800 dark:text-slate-200 tracking-tight">
                  Target URL (Website or YouTube Video)
                </label>
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-indigo-50 dark:bg-indigo-950/50 text-indigo-700 dark:text-indigo-300 border border-indigo-200/60 dark:border-indigo-800/60">
                  <Sparkles className="w-3 h-3 text-indigo-500 dark:text-indigo-400 shrink-0" />
                  <span>Web & YouTube Supported</span>
                </span>
              </div>
              <div className="relative flex items-center rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50/60 dark:bg-slate-950/40 focus-within:bg-white dark:focus-within:bg-slate-900 focus-within:border-slate-900 dark:focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-slate-900/10 dark:focus-within:ring-indigo-500/20 transition-all">
                <div className="pl-3.5 pr-2 text-slate-400 shrink-0">
                  <Globe className="w-4 h-4" />
                </div>
                <input
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://example-betting.com or https://youtube.com/watch?v=..."
                  className="w-full bg-transparent py-2.5 pr-3 text-xs sm:text-sm font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-none"
                />
                {url && (
                  <button
                    type="button"
                    onClick={() => setUrl("")}
                    className="pr-3 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 transition-colors cursor-pointer"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed">
                Enter a betting domain or any YouTube video/short promoting illegal gambling. Videos are automatically downloaded, transcribed, and analyzed for influencer Telegram/WhatsApp and referral links.
              </p>
            </div>

            {/* Compact YouTube Auth Cookies Strip */}
            <div className="px-3 py-2 bg-slate-50/70 dark:bg-slate-950/40 rounded-xl border border-slate-200/80 dark:border-slate-800 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <Cookie className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                <span className="text-[11px] font-medium text-slate-600 dark:text-slate-300 truncate">
                  YouTube 18+ Auth:
                </span>
                {ytCookies.has_cookies ? (
                  <span className="text-[10px] bg-emerald-100 text-emerald-800 dark:bg-emerald-950/80 dark:text-emerald-300 px-2 py-0.5 rounded-full font-medium inline-flex items-center gap-1 border border-emerald-200/60 dark:border-emerald-800/60 shrink-0">
                    <CheckCircle2 className="w-2.5 h-2.5 text-emerald-600" /> Active ({ytCookies.size_bytes.toLocaleString()}B)
                  </span>
                ) : (
                  <span className="text-[10px] bg-amber-100 text-amber-800 dark:bg-amber-950/80 dark:text-amber-300 px-2 py-0.5 rounded-full font-medium inline-flex items-center gap-1 border border-amber-200/60 dark:border-amber-800/60 shrink-0">
                    <AlertCircle className="w-2.5 h-2.5 text-amber-600" /> Optional for 18+ Videos
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() => setShowCookieModal(true)}
                className="text-[11px] font-semibold text-blue-600 dark:text-blue-400 hover:underline cursor-pointer shrink-0"
              >
                {ytCookies.has_cookies ? "Manage Cookies" : "Add cookies.txt"}
              </button>
            </div>

            <button
              type="button"
              onClick={handleStartCrawl}
              disabled={isCrawling || !url}
              className={`group relative w-full h-11 rounded-xl text-xs sm:text-sm font-semibold transition-all duration-200 flex items-center justify-center gap-2 select-none ${
                !url || isCrawling
                  ? "bg-slate-100/90 dark:bg-slate-800/60 text-slate-500 dark:text-slate-400 border border-slate-200/90 dark:border-slate-800 cursor-not-allowed"
                  : "bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 active:scale-[0.99] text-white shadow-sm shadow-blue-600/20 hover:shadow-md cursor-pointer"
              }`}
            >
              {isCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Investigating Target...</span>
                </>
              ) : (
                <>
                  <Search className="w-4 h-4 opacity-80" />
                  <span>Start Investigation (Web / YouTube)</span>
                  <ArrowRight className="w-4 h-4 ml-1 opacity-70 transition-transform group-hover:translate-x-1" />
                </>
              )}
            </button>
          </CardContent>
        </Card>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5 px-1">
            <div className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-white/70 dark:bg-slate-900/60 border border-slate-200/70 dark:border-slate-800/80 text-xs text-slate-600 dark:text-slate-300 shadow-2xs">
              <div className="w-7 h-7 rounded-lg bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
                <ShieldCheck className="w-3.5 h-3.5" />
              </div>
              <span className="font-medium leading-tight">Autonomous Navigation</span>
            </div>
            <div className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-white/70 dark:bg-slate-900/60 border border-slate-200/70 dark:border-slate-800/80 text-xs text-slate-600 dark:text-slate-300 shadow-2xs">
              <div className="w-7 h-7 rounded-lg bg-amber-50 dark:bg-amber-950/60 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0">
                <Zap className="w-3.5 h-3.5" />
              </div>
              <span className="font-medium leading-tight">Payment &amp; UPI Extraction</span>
            </div>
            <div className="flex items-center gap-2.5 px-3.5 py-2.5 rounded-xl bg-white/70 dark:bg-slate-900/60 border border-slate-200/70 dark:border-slate-800/80 text-xs text-slate-600 dark:text-slate-300 shadow-2xs">
              <div className="w-7 h-7 rounded-lg bg-indigo-50 dark:bg-indigo-950/60 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
                <FileText className="w-3.5 h-3.5" />
              </div>
              <span className="font-medium leading-tight">Autonomous PDF/DOCX Report Generation</span>
            </div>
          </div>
        </div>
      )}

      {crawlMode === "batch" && (
        <Card className="overflow-hidden border-slate-200/90 dark:border-slate-800 shadow-[0_8px_30px_rgba(15,23,42,0.05)] dark:shadow-none rounded-2xl max-w-2xl mx-auto bg-white dark:bg-slate-900">
          <div className="h-1 w-full bg-gradient-to-r from-blue-600 via-indigo-500 to-violet-500" />
          <CardContent className="p-6 space-y-5">
            <div className="space-y-2">
              <label className="text-xs font-semibold text-slate-800 dark:text-slate-200">Complaint Number</label>
              <input
                type="text"
                value={complaintId}
                onChange={(e) => setComplaintId(e.target.value)}
                placeholder="e.g. 194"
                className="w-full border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2.5 text-xs sm:text-sm bg-slate-50/60 dark:bg-slate-950/40 focus:bg-white dark:focus:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900 dark:focus:border-indigo-500 dark:text-white font-mono transition-all"
              />
            </div>

            <div className="space-y-2">
              <label className="text-xs font-semibold text-slate-800 dark:text-slate-200">List of URLs (One per line)</label>
              <textarea
                value={batchUrls}
                onChange={(e) => setBatchUrls(e.target.value)}
                placeholder={"https://url1.com\nhttps://url2.com"}
                rows={5}
                className="w-full border border-slate-200 dark:border-slate-700 rounded-xl p-3 text-xs sm:text-sm bg-slate-50/60 dark:bg-slate-950/40 focus:bg-white dark:focus:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900 dark:focus:border-indigo-500 dark:text-white font-mono transition-all"
              />
            </div>

            <button
              type="button"
              onClick={handleStartBatch}
              disabled={isBatchCrawling || !complaintId || !batchUrls}
              className={`group relative w-full h-11 rounded-xl text-xs sm:text-sm font-semibold transition-all duration-200 flex items-center justify-center gap-2 select-none ${
                !complaintId || !batchUrls || isBatchCrawling
                  ? "bg-slate-100/90 dark:bg-slate-800/60 text-slate-500 dark:text-slate-400 border border-slate-200/90 dark:border-slate-800 cursor-not-allowed"
                  : "bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 active:scale-[0.99] text-white shadow-sm shadow-blue-600/20 hover:shadow-md cursor-pointer"
              }`}
            >
              {isBatchCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Queueing Batch Crawl...</span>
                </>
              ) : (
                <>
                  <Zap className="w-4 h-4 opacity-80" />
                  <span>Start Batch Investigation</span>
                  <ArrowRight className="w-4 h-4 ml-1 opacity-70 transition-transform group-hover:translate-x-1" />
                </>
              )}
            </button>
          </CardContent>
        </Card>
      )}

      {crawlMode === "sync" && (
        <div className="space-y-4">
          {/* Top Compact Google Sheets Sync Toolbar */}
          <div className="p-3.5 bg-white dark:bg-slate-900 rounded-2xl border border-slate-200/80 dark:border-slate-800 shadow-xs space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="w-7 h-7 rounded-lg bg-emerald-500/10 flex items-center justify-center text-emerald-600 dark:text-emerald-400 shrink-0">
                  <Layers className="w-3.5 h-3.5" />
                </div>
                <span className="text-xs font-bold text-slate-900 dark:text-white">
                  Google Sheet Seed Account Sync
                </span>
                <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200/80 dark:border-emerald-800/60 text-[10px] text-emerald-700 dark:text-emerald-300 font-medium">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-500 animate-pulse" />
                  Auto-Sync Active (Every 4h)
                </span>
              </div>
              {syncConfig?.last_sync_time ? (
                <span className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">
                  Last Synced: {syncConfig.last_sync_time}
                </span>
              ) : (
                <span className="text-[11px] text-slate-400">
                  Scheduled Background Sync Active
                </span>
              )}
            </div>

            {/* URL input and force sync button in one sleek row */}
            <div className="flex flex-col sm:flex-row items-center gap-2">
              <div className="relative flex-1 w-full">
                <input
                  type="url"
                  value={sheetUrl}
                  onChange={(e) => setSheetUrl(e.target.value)}
                  placeholder="https://docs.google.com/spreadsheets/d/.../edit"
                  className="w-full bg-slate-50/70 dark:bg-slate-950/50 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono focus:bg-white dark:focus:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900 dark:focus:border-indigo-500 dark:text-white transition-all"
                />
              </div>
              <button
                type="button"
                onClick={handleSyncSheet}
                disabled={isSyncing || !sheetUrl}
                className={`group px-4 py-2 rounded-xl text-xs font-semibold transition-all duration-150 flex items-center justify-center gap-1.5 shrink-0 select-none ${
                  !sheetUrl || isSyncing
                    ? "bg-slate-100 dark:bg-slate-800/60 text-slate-400 dark:text-slate-500 border border-slate-200/80 dark:border-slate-800 cursor-not-allowed"
                    : "bg-slate-900 hover:bg-slate-800 active:scale-[0.99] text-white dark:bg-white dark:text-slate-900 dark:hover:bg-slate-100 shadow-sm cursor-pointer"
                }`}
              >
                {isSyncing ? (
                  <>
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    <span>Syncing...</span>
                  </>
                ) : (
                  <>
                    <RefreshCw className="w-3.5 h-3.5 opacity-80" />
                    <span>Force Sync</span>
                    <ArrowRight className="w-3.5 h-3.5 ml-0.5 opacity-70 transition-transform group-hover:translate-x-0.5" />
                  </>
                )}
              </button>
            </div>

            {syncStatus && (
              <p className="text-[11px] font-medium text-slate-700 dark:text-slate-300 p-2 rounded-lg bg-slate-50 dark:bg-slate-800/60 border border-slate-200/60 dark:border-slate-700/60">
                {syncStatus}
              </p>
            )}
          </div>

          {/* Seed Accounts Directory & Search Bar */}
          <Card className="border-slate-200/80 dark:border-slate-800 shadow-sm rounded-2xl bg-white dark:bg-slate-900 overflow-hidden">
            <CardHeader className="pb-3 pt-4 px-5 flex flex-row items-center justify-between border-b border-slate-100 dark:border-slate-800">
              <div>
                <CardTitle className="text-sm font-bold flex items-center gap-2 text-slate-900 dark:text-white">
                  <Key className="w-4 h-4 text-cyan-600 dark:text-cyan-400" /> Synced Target Seed Accounts
                </CardTitle>
                <CardDescription className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                  Directory of target platform URLs and seed credentials used by the autonomous crawler.
                </CardDescription>
              </div>
              <span className="font-mono text-xs font-semibold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-2.5 py-1 rounded-full border border-slate-200/80 dark:border-slate-700">
                {filteredSeeds.length} / {seeds.length} Accounts
              </span>
            </CardHeader>

            <CardContent className="p-4 space-y-3">
              {/* Search Bar & Filter Chips */}
              <div className="flex flex-col sm:flex-row items-center gap-3">
                <div className="relative flex-1 w-full">
                  <Search className="absolute left-3 top-2.5 w-3.5 h-3.5 text-slate-400" />
                  <input
                    type="text"
                    value={seedSearch}
                    onChange={(e) => setSeedSearch(e.target.value)}
                    placeholder="Search target platform name, URL domain, username, or phone..."
                    className="w-full pl-9 pr-4 py-2 border border-slate-200 dark:border-slate-700 rounded-xl text-xs bg-slate-50/50 dark:bg-slate-950/40 focus:bg-white dark:focus:bg-slate-900 focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-900 dark:focus:border-indigo-500 dark:text-white transition-all font-sans"
                  />
                </div>

                <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl text-xs self-stretch sm:self-auto shrink-0 border border-slate-200/60 dark:border-slate-700/60">
                  <button
                    type="button"
                    onClick={() => setSeedFilter("all")}
                    className={`px-3 py-1 rounded-lg font-semibold text-[11px] transition-colors cursor-pointer ${
                      seedFilter === "all" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 dark:text-slate-400 hover:text-slate-900"
                    }`}
                  >
                    All ({seeds.length})
                  </button>
                  <button
                    type="button"
                    onClick={() => setSeedFilter("otp")}
                    className={`px-3 py-1 rounded-lg font-semibold text-[11px] transition-colors cursor-pointer ${
                      seedFilter === "otp" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 dark:text-slate-400 hover:text-slate-900"
                    }`}
                  >
                    OTP Req.
                  </button>
                  <button
                    type="button"
                    onClick={() => setSeedFilter("mobile")}
                    className={`px-3 py-1 rounded-lg font-semibold text-[11px] transition-colors cursor-pointer ${
                      seedFilter === "mobile" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-xs" : "text-slate-500 dark:text-slate-400 hover:text-slate-900"
                    }`}
                  >
                    Mobile Login
                  </button>
                </div>
              </div>

              {/* Seed Accounts Table */}
              {isLoadingSeeds ? (
                <div className="py-16 text-center text-slate-400 flex items-center justify-center gap-2 text-xs">
                  <Loader2 className="w-4 h-4 animate-spin text-cyan-600" /> Loading seed accounts directory...
                </div>
              ) : filteredSeeds.length === 0 ? (
                <div className="py-16 text-center text-slate-400 text-xs italic">
                  No seed accounts found matching "{seedSearch}"
                </div>
              ) : (
                <div className="border border-slate-200/90 dark:border-slate-800 rounded-xl overflow-x-auto overflow-y-auto max-h-[calc(100vh-400px)] min-h-[320px]">
                  <table className="w-full min-w-[820px] text-left text-xs border-collapse table-fixed">
                    <thead className="bg-slate-50 dark:bg-slate-800/95 sticky top-0 z-10 border-b border-slate-200 dark:border-slate-700 font-semibold text-slate-700 dark:text-slate-300">
                      <tr>
                        <th className="p-3 w-[22%]">Platform Name</th>
                        <th className="p-3 w-[28%]">Target URL</th>
                        <th className="p-3 w-[24%]">Login Credentials</th>
                        <th className="p-3 w-[12%]">Requirements</th>
                        <th className="p-3 w-[14%] text-right pr-4">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-sans">
                      {paginatedSeeds.map((seed, idx) => (
                        <tr key={idx} className="hover:bg-slate-50/90 dark:hover:bg-slate-800/50 transition-colors">
                          <td className="p-3 font-semibold text-slate-900 dark:text-white truncate">
                            <span className="flex items-center gap-2 truncate">
                              <span className="w-2 h-2 rounded-full bg-cyan-500 shrink-0" />
                              <span className="truncate">{seed.name}</span>
                            </span>
                          </td>
                          <td className="p-3 font-mono text-[11px] text-blue-600 dark:text-blue-400 truncate">
                            <a href={seed.url} target="_blank" rel="noopener noreferrer" className="hover:underline inline-flex items-center gap-1 max-w-full truncate">
                              <span className="truncate">{seed.url}</span>
                              <ExternalLink className="w-3 h-3 shrink-0 text-slate-400 ml-0.5" />
                            </a>
                          </td>
                          <td className="p-3 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                            {seed.username && seed.username !== "N/A" && (
                              <div className="truncate"><span className="text-slate-400 text-[10px]">User:</span> {seed.username}</div>
                            )}
                            {seed.mobile && seed.mobile !== "N/A" && (
                              <div className="truncate"><span className="text-slate-400 text-[10px]">Mob:</span> {seed.mobile}</div>
                            )}
                            {seed.password && seed.password !== "N/A" && (
                              <div className="text-slate-400 text-[10px]">Pass: ********</div>
                            )}
                          </td>
                          <td className="p-3 whitespace-nowrap">
                            <span className={`px-2 py-0.5 rounded text-[10px] font-semibold inline-block ${
                              seed.otp?.toLowerCase().startsWith("y")
                                ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300 border border-amber-200/60 dark:border-amber-900/60"
                                : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400 border border-slate-200/60 dark:border-slate-700/60"
                            }`}>
                              OTP: {seed.otp || "No"}
                            </span>
                          </td>
                          <td className="p-3 text-right whitespace-nowrap pr-4">
                            <button
                              type="button"
                              onClick={() => handleLaunchSeedUrl(seed.url)}
                              className="bg-slate-900 hover:bg-slate-800 active:scale-[0.98] text-white dark:bg-cyan-600 dark:hover:bg-cyan-500 font-semibold text-[11px] px-2.5 py-1 rounded-lg transition-all inline-flex items-center gap-1 shadow-2xs cursor-pointer"
                            >
                              <Play className="w-3 h-3 fill-current" />
                              <span>Investigate</span>
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <PaginationControls
                currentPage={safeSeedPage}
                totalItems={filteredSeeds.length}
                pageSize={seedPageSize}
                onPageChange={setSeedPage}
                onPageSizeChange={setSeedPageSize}
                itemLabel="seed accounts"
              />
            </CardContent>
          </Card>
        </div>
      )}

      {/* YouTube Cookies Management Modal */}
      {showCookieModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-150">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl w-full max-w-xl shadow-2xl overflow-hidden flex flex-col max-h-[90vh]">
            {/* Header */}
            <div className="flex items-center justify-between px-6 py-4 border-b border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-900/50">
              <div className="flex items-center gap-3">
                <div className="w-9 h-9 rounded-xl bg-amber-500/10 flex items-center justify-center text-amber-600 dark:text-amber-400">
                  <Cookie className="w-5 h-5" />
                </div>
                <div>
                  <h3 className="text-sm font-bold text-slate-900 dark:text-slate-100">
                    YouTube Authentication Cookies
                  </h3>
                  <p className="text-xs text-slate-500 dark:text-slate-400">
                    Required for 18+ Age-Restricted & Gambling videos
                  </p>
                </div>
              </div>
              <button
                onClick={() => setShowCookieModal(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Content */}
            <div className="p-6 overflow-y-auto space-y-4">
              {/* Current Status Banner */}
              <div className="p-3 bg-slate-50 dark:bg-slate-800/50 rounded-xl border border-slate-200 dark:border-slate-700 flex items-center justify-between">
                <div>
                  <div className="text-xs font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                    Current Cookie Status:
                    {ytCookies.has_cookies ? (
                      <span className="text-emerald-600 dark:text-emerald-400 font-bold flex items-center gap-1">
                        <CheckCircle2 className="w-3.5 h-3.5" /> Active ({ytCookies.source})
                      </span>
                    ) : (
                      <span className="text-amber-600 dark:text-amber-400 font-bold flex items-center gap-1">
                        <AlertCircle className="w-3.5 h-3.5" /> Not Configured
                      </span>
                    )}
                  </div>
                  {ytCookies.has_cookies && (
                    <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                      File Size: {ytCookies.size_bytes.toLocaleString()} bytes • Updated: {ytCookies.last_modified}
                    </div>
                  )}
                </div>
                {ytCookies.has_cookies && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleRemoveCookies}
                    className="text-xs h-7 text-red-600 dark:text-red-400 hover:bg-red-50 dark:hover:bg-red-950/40 border-red-200 dark:border-red-900"
                  >
                    <Trash2 className="w-3 h-3 mr-1" /> Remove
                  </Button>
                )}
              </div>

              {/* Instructions */}
              <div className="p-3 bg-blue-50/70 dark:bg-blue-950/30 rounded-xl border border-blue-200 dark:border-blue-900/60 text-[11px] text-blue-900 dark:text-blue-300 space-y-1">
                <div className="font-bold flex items-center gap-1.5 text-xs text-blue-950 dark:text-blue-200">
                  <FileCode className="w-3.5 h-3.5" /> How to get YouTube cookies:
                </div>
                <ol className="list-decimal list-inside space-y-0.5 pl-1 opacity-90">
                  <li>In Chrome or Firefox, install the free extension <strong>"Get cookies.txt LOCALLY"</strong>.</li>
                  <li>Go to <strong>youtube.com</strong> while signed in to your account.</li>
                  <li>Click the extension icon and copy the cookies text or download <code className="font-mono">cookies.txt</code>.</li>
                  <li>Paste the text below or upload the file.</li>
                </ol>
              </div>

              {/* Tabs */}
              <div className="flex bg-slate-100 dark:bg-slate-800 p-1 rounded-lg">
                <button
                  type="button"
                  onClick={() => setCookieUploadTab("paste")}
                  className={`flex-1 py-1 text-xs font-semibold rounded-md transition-colors ${
                    cookieUploadTab === "paste"
                      ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Paste cookies.txt
                </button>
                <button
                  type="button"
                  onClick={() => setCookieUploadTab("upload")}
                  className={`flex-1 py-1 text-xs font-semibold rounded-md transition-colors ${
                    cookieUploadTab === "upload"
                      ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
                      : "text-slate-600 hover:text-slate-900 dark:text-slate-400"
                  }`}
                >
                  Upload File
                </button>
              </div>

              {cookieUploadTab === "paste" ? (
                <div className="space-y-2">
                  <textarea
                    value={cookieText}
                    onChange={(e) => setCookieText(e.target.value)}
                    placeholder="# Netscape HTTP Cookie File&#10;# https://curl.se/docs/http-cookies.html&#10;.youtube.com	TRUE	/	TRUE	1791191000	SID	..."
                    rows={7}
                    className="w-full border border-slate-200 dark:border-slate-700 rounded-lg p-2.5 text-xs font-mono focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-950 dark:text-slate-100"
                  />
                  <Button
                    onClick={handleSaveCookies}
                    disabled={isSavingCookies || !cookieText.trim()}
                    className="w-full bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 text-white font-bold h-9 text-xs rounded-lg"
                  >
                    {isSavingCookies ? <Loader2 className="w-3.5 h-3.5 animate-spin mr-1.5" /> : <Upload className="w-3.5 h-3.5 mr-1.5" />}
                    Save Cookies to Server
                  </Button>
                </div>
              ) : (
                <div className="space-y-3">
                  <div className="border-2 border-dashed border-slate-200 dark:border-slate-700 rounded-xl p-6 text-center hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors">
                    <input
                      type="file"
                      accept=".txt"
                      id="cookie-file-input"
                      onChange={handleFileUpload}
                      className="hidden"
                    />
                    <label htmlFor="cookie-file-input" className="cursor-pointer space-y-2 block">
                      <div className="w-10 h-10 rounded-full bg-amber-500/10 text-amber-600 dark:text-amber-400 mx-auto flex items-center justify-center">
                        <Upload className="w-5 h-5" />
                      </div>
                      <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                        Click to select cookies.txt
                      </div>
                      <div className="text-[11px] text-slate-400">
                        Only Netscape-formatted .txt files accepted
                      </div>
                    </label>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
