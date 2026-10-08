"use client";

import { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { Globe, Bot, Loader2, RefreshCw, FileText, CheckCircle2, AlertCircle, Search, ExternalLink, ShieldCheck, Key, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { toast } from "sonner";

export function WebInvestigatorView() {
  const router = useRouter();
  const [crawlMode, setCrawlMode] = useState<"single" | "batch" | "sync">("single");

  // Single URL state
  const [url, setUrl] = useState("");
  const [duration, setDuration] = useState(50);
  const [isCrawling, setIsCrawling] = useState(false);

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
    if (crawlMode === "sync") {
      fetchSeeds();
      fetchSyncStatus();
    }
  }, [crawlMode]);

  const handleStartCrawl = async () => {
    if (!url) {
      toast.error("Please enter a Target Website URL.");
      return;
    }
    setIsCrawling(true);
    try {
      const res = await axios.post("/api/crawl", {
        url,
        duration: Number(duration)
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
        urls: urlList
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
        <h2 className="text-2xl font-extrabold text-slate-900 dark:text-white flex items-center justify-center gap-2">
          <span>🌐</span> Web Investigator
        </h2>
        <p className="text-sm text-slate-500 dark:text-slate-400 max-w-md mx-auto">
          Stealth headless browser recording with automatic splash screen bypass and OTP intercept.
        </p>
      </div>

      <div className="flex justify-center bg-slate-100 dark:bg-slate-800 p-1 rounded-xl max-w-md mx-auto">
        <button
          onClick={() => setCrawlMode("single")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors ${
            crawlMode === "single"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          Single URL
        </button>
        <button
          onClick={() => setCrawlMode("batch")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors ${
            crawlMode === "batch"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          Batch Processing
        </button>
        <button
          onClick={() => setCrawlMode("sync")}
          className={`flex-1 py-1.5 px-3 text-xs font-semibold rounded-lg transition-colors ${
            crawlMode === "sync"
              ? "bg-white text-slate-900 shadow-sm dark:bg-slate-700 dark:text-white"
              : "text-slate-600 hover:text-slate-900 dark:text-slate-300"
          }`}
        >
          📊 Seed Sync & Directory
        </button>
      </div>

      {crawlMode === "single" && (
        <Card className="border-slate-200 dark:border-slate-800 shadow-sm max-w-2xl mx-auto">
          <CardContent className="pt-6 space-y-5">
            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-200">Target Website URL</label>
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://example-betting.com"
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white font-mono"
              />
            </div>

            <Button
              onClick={handleStartCrawl}
              disabled={isCrawling || !url}
              className="w-full bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-700 text-white font-bold h-11 rounded-lg"
            >
              {isCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  Crawling & Recording...
                </>
              ) : (
                "🔍 Start Investigation"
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
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white font-mono"
              />
            </div>

            <div className="space-y-2">
              <label className="text-xs font-bold text-slate-700 dark:text-slate-200">List of URLs (One per line)</label>
              <textarea
                value={batchUrls}
                onChange={(e) => setBatchUrls(e.target.value)}
                placeholder={"https://url1.com\nhttps://url2.com"}
                rows={5}
                className="w-full border border-slate-200 dark:border-slate-700 rounded-lg p-3 text-sm focus:outline-none focus:ring-2 focus:ring-slate-900 dark:bg-slate-900 dark:text-white font-mono"
              />
            </div>

            <Button
              onClick={handleStartBatch}
              disabled={isBatchCrawling || !complaintId || !batchUrls}
              className="w-full bg-slate-900 hover:bg-slate-800 dark:bg-blue-600 dark:hover:bg-blue-700 text-white font-bold h-11 rounded-lg"
            >
              {isBatchCrawling ? (
                <>
                  <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                  Queueing Batch Crawl...
                </>
              ) : (
                "⚡ Start Batch Investigation"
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
                <span>📊</span> Google Sheets Seed Account Sync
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
    </div>
  );
}
