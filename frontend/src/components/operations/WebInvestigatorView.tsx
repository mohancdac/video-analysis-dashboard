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
  Sparkles
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";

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
        setSyncStatus(`✔ ${res.data.message}`);
        toast.success("Credentials synced successfully!");
        fetchSeeds();
        fetchSyncStatus();
      } else {
        setSyncStatus(`❌ ${res.data.message}`);
        toast.error("Sync failed.");
      }
    } catch (err: any) {
      console.error(err);
      setSyncStatus(`❌ ${err.message || "Failed to sync credentials"}`);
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

  return (
    <div className="max-w-4xl mx-auto py-6 space-y-6 font-sans">
      <div className="text-center space-y-2">
        <h2 className="text-2xl font-black text-slate-900 dark:text-white flex items-center justify-center gap-2.5">
          <Globe className="w-6 h-6 text-blue-600 dark:text-blue-400" />
          <span>Web Investigator</span>
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400 max-w-md mx-auto">
          Stealth headless browser recording with automatic splash screen bypass and OTP intercept.
        </p>
        <div className="pt-1">
          <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-blue-50 dark:bg-blue-950/40 border border-blue-200/80 dark:border-blue-800/60 text-xs text-blue-700 dark:text-blue-300 font-medium">
            <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
            <span>Investigator on Duty: <strong>{currentUser?.name || "Satyam"}</strong></span>
            <span className="text-[10px] text-blue-500/80 font-mono">(@{currentUser?.username || "satyam"})</span>
          </span>
        </div>
      </div>

      <div className="flex justify-center bg-slate-100 dark:bg-slate-800 p-1 rounded-xl max-w-md mx-auto">
        <button
          onClick={() => setCrawlMode("single")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors cursor-pointer ${
            crawlMode === "single"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          Single URL
        </button>
        <button
          onClick={() => setCrawlMode("batch")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors cursor-pointer ${
            crawlMode === "batch"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          Batch Processing
        </button>
        <button
          onClick={() => setCrawlMode("sync")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors cursor-pointer ${
            crawlMode === "sync"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          <Layers className="w-3.5 h-3.5 mr-1.5 inline text-blue-600 dark:text-blue-400" />
          <span>Seed Sync & Directory</span>
        </button>
      </div>

      {crawlMode === "single" && (
        <Card className="border-slate-200 dark:border-slate-800 shadow-sm max-w-2xl mx-auto">
          <CardContent className="pt-6 space-y-5">
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <label className="text-xs font-bold text-slate-700 dark:text-slate-200">
                  Target URL (Website or YouTube Video)
                </label>
                <span className="text-[11px] font-medium text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/40 px-2 py-0.5 rounded border border-emerald-200 dark:border-emerald-800">
                  ✨ YouTube Videos & Shorts Supported
                </span>
              </div>
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://example-betting.com or https://youtube.com/watch?v=..."
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white font-mono"
              />
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Enter a betting domain or any YouTube video/short promoting illegal gambling. Videos are automatically downloaded, transcribed, and analyzed for influencer Telegram/WhatsApp and referral links.
              </p>
            </div>

            {/* YouTube Auth Cookies Strip */}
            <div className="p-3 bg-slate-50 dark:bg-slate-900/60 rounded-xl border border-slate-200 dark:border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-amber-500/10 flex items-center justify-center text-amber-600 dark:text-amber-400">
                  <Cookie className="w-4 h-4" />
                </div>
                <div>
                  <div className="text-xs font-semibold text-slate-800 dark:text-slate-200 flex items-center gap-2">
                    YouTube Authentication (cookies.txt)
                    {ytCookies.has_cookies ? (
                      <span className="text-[10px] bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300 px-2 py-0.5 rounded font-medium flex items-center gap-1">
                        <CheckCircle2 className="w-3 h-3 text-emerald-600" /> Active ({ytCookies.source})
                      </span>
                    ) : (
                      <span className="text-[10px] bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 px-2 py-0.5 rounded font-medium flex items-center gap-1">
                        <AlertCircle className="w-3 h-3 text-amber-600" /> Required for 18+ Videos
                      </span>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">
                    {ytCookies.has_cookies
                      ? `Session cookies active (${ytCookies.size_bytes.toLocaleString()} bytes). Age-restricted & 18+ videos unlocked.`
                      : "Required if a YouTube video is age-restricted ('Sign in to confirm your age')."}
                  </div>
                </div>
              </div>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => setShowCookieModal(true)}
                className="text-xs h-8 px-3 font-medium border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-50 cursor-pointer"
              >
                {ytCookies.has_cookies ? (
                  "Manage Cookies"
                ) : (
                  <span className="flex items-center gap-1.5">
                    <Cookie className="w-3.5 h-3.5 text-amber-500" />
                    <span>Add cookies.txt</span>
                  </span>
                )}
              </Button>
            </div>

            <Button
              onClick={handleStartCrawl}
              disabled={isCrawling || !url}
              className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white font-bold h-11 rounded-xl shadow-xs transition-all flex items-center justify-center gap-2 cursor-pointer"
            >
              {isCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Investigating Target...</span>
                </>
              ) : (
                <>
                  <Search className="w-4 h-4" />
                  <span>Start Investigation (Web / YouTube)</span>
                </>
              )}
            </Button>
          </CardContent>
        </Card>
      )}

      {crawlMode === "batch" && (
        <Card className="border-slate-200 dark:border-slate-800 shadow-sm max-w-2xl mx-auto">
          <CardContent className="pt-6 space-y-5">
            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-200">Complaint Number</label>
              <input
                type="text"
                value={complaintId}
                onChange={(e) => setComplaintId(e.target.value)}
                placeholder="e.g. 194"
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 dark:bg-slate-900 dark:text-white font-mono"
              />
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-200">List of URLs (One per line)</label>
              <textarea
                value={batchUrls}
                onChange={(e) => setBatchUrls(e.target.value)}
                placeholder={"https://url1.com\nhttps://url2.com"}
                rows={5}
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg p-3 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 dark:bg-slate-900 dark:text-white font-mono"
              />
            </div>

            <Button
              onClick={handleStartBatch}
              disabled={isBatchCrawling || !complaintId || !batchUrls}
              className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white font-bold h-11 rounded-xl shadow-xs transition-all flex items-center justify-center gap-2 cursor-pointer"
            >
              {isBatchCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin" />
                  <span>Queueing Batch Crawl...</span>
                </>
              ) : (
                <>
                  <Zap className="w-4 h-4" />
                  <span>Start Batch Investigation</span>
                </>
              )}
            </Button>
          </CardContent>
        </Card>
      )}

      {crawlMode === "sync" && (
        <div className="space-y-6">
          {/* Google Sheets Sync Box */}
          <Card className="border-slate-200 dark:border-slate-800 shadow-sm">
            <CardHeader className="pb-3">
              <CardTitle className="text-base font-bold flex items-center gap-2 text-slate-900 dark:text-white">
                <Layers className="w-4 h-4 text-emerald-600" />
                <span>Google Sheets Seed Account Sync</span>
              </CardTitle>
              <CardDescription className="text-xs text-slate-500 dark:text-slate-400">
                Link an online Google Sheet CSV export to dynamically sync seed login credentials without redeploying.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-lg bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/50">
                <div className="flex items-center gap-2">
                  <span className="relative flex h-2 w-2">
                    <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75"></span>
                    <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500"></span>
                  </span>
                  <span className="text-xs font-bold text-emerald-800 dark:text-emerald-300">
                    Auto-Sync Active (Every 4 Hours)
                  </span>
                </div>
                {syncConfig?.last_sync_time ? (
                  <span className="text-[11px] font-medium text-emerald-700/80 dark:text-emerald-400/80">
                    Last Synced: {syncConfig.last_sync_time}
                  </span>
                ) : (
                  <span className="text-[11px] font-medium text-slate-500 dark:text-slate-400">
                    Scheduled Background Sync Active
                  </span>
                )}
              </div>

              <div className="space-y-2">
                <label className="text-xs font-bold text-slate-700 dark:text-slate-200">Google Sheet Share URL</label>
                <input
                  type="url"
                  value={sheetUrl}
                  onChange={(e) => setSheetUrl(e.target.value)}
                  placeholder="https://docs.google.com/spreadsheets/d/.../edit"
                  className="w-full border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white font-mono"
                />
              </div>
              <Button
                onClick={handleSyncSheet}
                disabled={isSyncing || !sheetUrl}
                className="w-full bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-700 text-white font-bold h-11 rounded-lg"
              >
                {isSyncing ? (
                  <>
                    <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                    Syncing Seed Credentials...
                  </>
                ) : (
                  <>
                    <RefreshCw className="w-4 h-4 mr-2" />
                    🔑 Force Sync Now
                  </>
                )}
              </Button>
              {syncStatus && (
                <p className="text-xs font-semibold text-slate-700 dark:text-slate-200 p-3 rounded-lg bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
                  {syncStatus}
                </p>
              )}
            </CardContent>
          </Card>

          {/* Seed Accounts Directory & Search Bar */}
          <Card className="border-slate-200 dark:border-slate-800 shadow-sm">
            <CardHeader className="pb-3 flex flex-row items-center justify-between">
              <div>
                <CardTitle className="text-base font-bold flex items-center gap-2 text-slate-900 dark:text-white">
                  <Key className="w-4 h-4 text-cyan-600 dark:text-cyan-400" /> Synced Target Seed Accounts
                </CardTitle>
                <CardDescription className="text-xs text-slate-500 dark:text-slate-400">
                  Directory of target platform URLs and seed credentials used by the autonomous crawler.
                </CardDescription>
              </div>
              <span className="font-mono text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 px-3 py-1 rounded-full border border-slate-200 dark:border-slate-700">
                {filteredSeeds.length} / {seeds.length} URLs
              </span>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Search Bar & Filter Chips */}
              <div className="flex flex-col sm:flex-row items-center gap-3">
                <div className="relative flex-1 w-full">
                  <Search className="absolute left-3 top-2.5 w-4 h-4 text-slate-400" />
                  <input
                    type="text"
                    value={seedSearch}
                    onChange={(e) => setSeedSearch(e.target.value)}
                    placeholder="Search target platform name, URL domain, username, or phone..."
                    className="w-full pl-9 pr-4 py-2 border border-slate-200 dark:border-slate-700 rounded-lg text-xs focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white"
                  />
                </div>

                <div className="flex items-center gap-1 bg-slate-100 dark:bg-slate-800 p-1 rounded-lg text-xs self-stretch sm:self-auto">
                  <button
                    onClick={() => setSeedFilter("all")}
                    className={`px-2.5 py-1 rounded font-semibold text-[11px] transition-colors ${
                      seedFilter === "all" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-sm" : "text-slate-600 dark:text-slate-400"
                    }`}
                  >
                    All ({seeds.length})
                  </button>
                  <button
                    onClick={() => setSeedFilter("otp")}
                    className={`px-2.5 py-1 rounded font-semibold text-[11px] transition-colors ${
                      seedFilter === "otp" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-sm" : "text-slate-600 dark:text-slate-400"
                    }`}
                  >
                    OTP Req.
                  </button>
                  <button
                    onClick={() => setSeedFilter("mobile")}
                    className={`px-2.5 py-1 rounded font-semibold text-[11px] transition-colors ${
                      seedFilter === "mobile" ? "bg-white dark:bg-slate-700 text-slate-900 dark:text-white shadow-sm" : "text-slate-600 dark:text-slate-400"
                    }`}
                  >
                    Mobile Login
                  </button>
                </div>
              </div>

              {/* Seed Accounts Table */}
              {isLoadingSeeds ? (
                <div className="py-12 text-center text-slate-400 flex items-center justify-center gap-2 text-xs">
                  <Loader2 className="w-4 h-4 animate-spin text-cyan-600" /> Loading seed accounts directory...
                </div>
              ) : filteredSeeds.length === 0 ? (
                <div className="py-12 text-center text-slate-400 text-xs italic">
                  No seed accounts found matching "{seedSearch}"
                </div>
              ) : (
                <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-x-auto max-h-[500px] overflow-y-auto">
                  <table className="w-full text-left text-xs border-collapse">
                    <thead className="bg-slate-50 dark:bg-slate-800/80 sticky top-0 border-b border-slate-200 dark:border-slate-700 font-bold text-slate-700 dark:text-slate-300">
                      <tr>
                        <th className="p-3">Platform Name</th>
                        <th className="p-3">Target URL</th>
                        <th className="p-3">Login Credentials</th>
                        <th className="p-3">Requirements</th>
                        <th className="p-3 text-right">Action</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-sans">
                      {filteredSeeds.map((seed, idx) => (
                        <tr key={idx} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/50 transition-colors">
                          <td className="p-3 font-bold text-slate-900 dark:text-white whitespace-nowrap">
                            <span className="flex items-center gap-1.5">
                              <span className="w-2 h-2 rounded-full bg-cyan-500 shrink-0" />
                              {seed.name}
                            </span>
                          </td>
                          <td className="p-3 font-mono text-[11px] text-blue-600 dark:text-blue-400 max-w-xs truncate">
                            <a href={seed.url} target="_blank" rel="noopener noreferrer" className="hover:underline flex items-center gap-1 truncate">
                              {seed.url} <ExternalLink className="w-3 h-3 shrink-0 text-slate-400" />
                            </a>
                          </td>
                          <td className="p-3 font-mono text-[11px] text-slate-700 dark:text-slate-300">
                            {seed.username && seed.username !== "N/A" && (
                              <div><span className="text-slate-400 text-[10px]">User:</span> {seed.username}</div>
                            )}
                            {seed.mobile && seed.mobile !== "N/A" && (
                              <div><span className="text-slate-400 text-[10px]">Mob:</span> {seed.mobile}</div>
                            )}
                            {seed.password && seed.password !== "N/A" && (
                              <div className="text-slate-400 text-[10px]">Pass: ********</div>
                            )}
                          </td>
                          <td className="p-3 whitespace-nowrap space-x-1">
                            <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                              seed.otp?.toLowerCase().startsWith("y")
                                ? "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                                : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                            }`}>
                              OTP: {seed.otp || "No"}
                            </span>
                          </td>
                          <td className="p-3 text-right whitespace-nowrap">
                            <button
                              onClick={() => handleLaunchSeedUrl(seed.url)}
                              className="bg-slate-900 hover:bg-slate-800 dark:bg-cyan-600 dark:hover:bg-cyan-700 text-white font-bold text-[11px] px-2.5 py-1 rounded-md transition-colors inline-flex items-center gap-1 shadow-sm"
                            >
                              <Play className="w-3 h-3 fill-current" /> Investigate
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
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
