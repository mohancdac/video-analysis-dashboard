"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { Radio, Download, CheckCircle2, AlertCircle, RefreshCw, FileText, Search, ExternalLink, Play, Send } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { toast } from "sonner";

export function OgPratsMonitorView() {
  const router = useRouter();
  const [detailedTasks, setDetailedTasks] = useState<any[]>([]);
  const [callbacks, setCallbacks] = useState<any[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [searchFilter, setSearchFilter] = useState("");
  const [dispatchingId, setDispatchingId] = useState<string | null>(null);

  // Ingestion Simulator state
  const [simCid, setSimCid] = useState("194");
  const [simJob, setSimJob] = useState("job_demo_2026");
  const [simUrls, setSimUrls] = useState("https://example.com");
  const [isSimulating, setIsSimulating] = useState(false);

  const fetchData = async () => {
    try {
      const [tasksRes, cbRes] = await Promise.all([
        axios.get("/api/analyses_detailed").catch(() => ({ data: [] })),
        axios.get("/api/v1/ingestion/callbacks").catch(() => ({ data: [] })),
      ]);
      setDetailedTasks(tasksRes.data || []);
      setCallbacks(cbRes.data || []);
    } catch (err) {
      console.error(err);
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 5000);
    return () => clearInterval(interval);
  }, []);

  const handleDispatchRetry = async (taskId: string) => {
    setDispatchingId(taskId);
    try {
      const res = await axios.post(`/api/v1/ingestion/callbacks/retry/${taskId}`);
      if (res.data && res.data.success) {
        toast.success(`✅ Callback delivered successfully for Task #${taskId}!`);
      } else {
        const preview = res.data?.response_preview || "Unknown error";
        const status = res.data?.http_status || "HTTP Error";
        toast.error(`❌ OG-PRATS: ${status} — ${preview}`);
      }
      fetchData();
    } catch (err: any) {
      toast.error(`Dispatch failed: ${err.response?.data?.detail || err.message}`);
    } finally {
      setDispatchingId(null);
    }
  };

  const handleSimulateIngestion = async () => {
    const urls = simUrls.split("\n").map((u) => u.trim()).filter(Boolean);
    if (!urls.length) {
      toast.error("Please enter at least one target URL.");
      return;
    }
    setIsSimulating(true);
    try {
      const payload = {
        complaint_number: simCid,
        job_id: simJob,
        targets: urls.map((u, i) => ({ url: u, target_id: `tgt_${i + 1}` })),
        duration: 60,
      };
      const res = await axios.post("/api/v1/investigate", payload);
      toast.success(`✅ Ingestion Accepted! Started ${urls.length} target(s).`);
      fetchData();
    } catch (err: any) {
      toast.error(`Ingestion error: ${err.response?.data?.detail || err.message}`);
    } finally {
      setIsSimulating(false);
    }
  };

  // Group completed tasks by complaint_id
  const complaintTasks = detailedTasks.filter((t) => t.complaint_id);
  const groupedComplaints: Record<string, any[]> = {};
  complaintTasks.forEach((t) => {
    const cid = t.complaint_id || "GENERAL";
    if (!groupedComplaints[cid]) groupedComplaints[cid] = [];
    groupedComplaints[cid].push(t);
  });

  const completedComplaintsCount = new Set(
    complaintTasks.filter((t) => t.status === "complete" || t.status === "completed").map((t) => t.complaint_id)
  ).size;
  const uniqueComplaintsCount = Object.keys(groupedComplaints).length;
  const activeTasksCount = detailedTasks.filter((t) => t.status === "processing").length;
  const successfulCallbacksCount = callbacks.filter((c) => c.success).length;

  return (
    <div className="max-w-6xl mx-auto py-6 space-y-6 font-sans">
      {/* Network Status Banner */}
      <div className="bg-gradient-to-r from-slate-900 to-slate-800 p-6 rounded-2xl text-white shadow-md">
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center gap-4">
          <div>
            <div className="text-[11px] font-extrabold uppercase tracking-widest text-slate-400">
              C-DAC Central Incident Integration Architecture
            </div>
            <h2 className="text-2xl font-black text-white mt-1 flex items-center gap-2">
              <span>📡</span> OG-PRATS Web Investigator Monitor
            </h2>
            <p className="text-xs text-slate-300 mt-1 max-w-xl">
              Live monitoring for ingested complaints, target ledgers, sequential execution status, and automated <code className="bg-slate-800 px-1.5 py-0.5 rounded text-cyan-300">.docx</code> callback delivery.
            </p>
          </div>
          <div className="flex flex-col gap-2 items-start md:items-end font-mono text-[11px]">
            <span className="bg-emerald-500/20 border border-emerald-500/50 text-emerald-300 px-3 py-1 rounded-full">
              ● INGESTION API: 10.244.1.33:8000
            </span>
            <span className="bg-blue-500/20 border border-blue-500/50 text-blue-300 px-3 py-1 rounded-full">
              ● CALLBACK DEST: 10.244.0.148:8000
            </span>
          </div>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
        <div className="bg-white border border-slate-200 rounded-xl p-4 text-center shadow-sm">
          <div className="text-[11px] font-bold text-slate-500 uppercase">Complaints Ingested</div>
          <div className="text-2xl font-black text-slate-900 font-mono my-1">{uniqueComplaintsCount}</div>
          <div className="text-[11px] font-semibold text-emerald-600">{completedComplaintsCount} Completed</div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 text-center shadow-sm">
          <div className="text-[11px] font-bold text-slate-500 uppercase">Live Crawls Active</div>
          <div className="text-2xl font-black text-slate-900 font-mono my-1">{activeTasksCount}</div>
          <div className="text-[11px] font-semibold text-blue-600">Autonomous Bots</div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 text-center shadow-sm">
          <div className="text-[11px] font-bold text-slate-500 uppercase">Callbacks Delivered</div>
          <div className="text-2xl font-black text-slate-900 font-mono my-1">{successfulCallbacksCount}</div>
          <div className="text-[11px] font-semibold text-emerald-600">To C-DAC Portal</div>
        </div>

        <div className="bg-white border border-slate-200 rounded-xl p-4 text-center shadow-sm">
          <div className="text-[11px] font-bold text-slate-500 uppercase">Total Target Ledgers</div>
          <div className="text-2xl font-black text-slate-900 font-mono my-1">{detailedTasks.length}</div>
          <div className="text-[11px] font-semibold text-slate-500">Assessment Reports</div>
        </div>
      </div>

      {/* 1. Ingested Complaints & Target Ledgers */}
      <Card className="border-slate-200 shadow-sm">
        <CardHeader className="pb-3 flex flex-row items-center justify-between">
          <div>
            <CardTitle className="text-sm font-bold flex items-center gap-2">
              📂 Ingested Complaints & Target Ledgers
            </CardTitle>
            <CardDescription className="text-xs">
              Organized by Complaint Number with direct report inspection, DOCX download, and callback dispatch options.
            </CardDescription>
          </div>
          <div className="relative w-64">
            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
            <input
              type="text"
              placeholder="Search domain, task #, complaint..."
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              className="w-full pl-9 pr-3 py-1.5 text-xs border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900"
            />
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          {Object.keys(groupedComplaints).length === 0 ? (
            <div className="p-8 text-center text-slate-400 text-xs italic">
              No external complaints ingested from OG-PRATS yet. Use the test simulator below or send a request to POST /api/v1/investigate.
            </div>
          ) : (
            Object.entries(groupedComplaints).map(([cid, tasks]) => {
              const filteredTasks = tasks.filter((t) => {
                if (!searchFilter) return true;
                const sf = searchFilter.toLowerCase();
                return (
                  cid.toLowerCase().includes(sf) ||
                  t.id.toString().includes(sf) ||
                  (t.video_name || "").toLowerCase().includes(sf)
                );
              });

              if (filteredTasks.length === 0) return null;
              const completedCount = filteredTasks.filter((t) => t.status === "complete" || t.status === "completed").length;

              return (
                <div key={cid} className="border border-slate-200 rounded-xl p-4 bg-slate-50/50 space-y-3">
                  <div className="flex items-center justify-between font-mono text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-extrabold text-slate-900 bg-white border border-slate-200 px-2.5 py-1 rounded-lg">
                        📂 Complaint #{cid}
                      </span>
                      <span className="text-slate-500 font-sans">
                        — {filteredTasks.length} Target URL(s)
                      </span>
                    </div>
                    <span className="bg-emerald-100 text-emerald-800 font-bold px-2.5 py-0.5 rounded-full text-[10px]">
                      🟢 {completedCount}/{filteredTasks.length} Completed
                    </span>
                  </div>

                  <div className="space-y-2">
                    {filteredTasks.map((t) => {
                      const isComplete = t.status === "complete" || t.status === "completed";
                      const isProc = t.status === "processing";
                      const isDisp = dispatchingId === t.id.toString();

                      return (
                        <div key={t.id} className="bg-white border border-slate-200 rounded-lg p-3 flex flex-col md:flex-row items-start md:items-center justify-between gap-3 text-xs">
                          <div className="space-y-0.5 font-mono">
                            <div className="font-bold text-slate-900 flex items-center gap-2">
                              <span>🌐 {t.video_name}</span>
                              {isComplete && (
                                <span className="bg-emerald-50 text-emerald-700 border border-emerald-200 text-[10px] font-bold px-2 py-0.5 rounded">
                                  ✔ Analyzed
                                </span>
                              )}
                              {isProc && (
                                <span className="bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-bold px-2 py-0.5 rounded animate-pulse">
                                  ⚡ Processing {Math.round((t.progress || 0) * 100)}%
                                </span>
                              )}
                            </div>
                            <div className="text-[10px] text-slate-400">
                              Job ID: {t.job_id || "web-investigate-auto"} | Task #{t.id}
                            </div>
                          </div>

                          <div className="flex items-center gap-2 w-full md:w-auto">
                            <Button
                              variant="outline"
                              size="sm"
                              onClick={() => router.push(`/?task=${t.id}`)}
                              className="h-8 text-xs font-semibold flex-1 md:flex-none"
                            >
                              <Search className="w-3.5 h-3.5 mr-1" /> View
                            </Button>

                            <a
                              href={`/api/analyses/${t.id}/export/docx`}
                              download={t.report_id ? `${t.report_id.replace(/\//g, '_')}.docx` : true}
                              className={`h-8 px-3 text-xs font-semibold rounded-lg border border-slate-200 bg-white hover:bg-slate-50 flex items-center justify-center gap-1 transition-colors flex-1 md:flex-none ${
                                !isComplete ? "opacity-50 pointer-events-none" : ""
                              }`}
                            >
                              <FileText className="w-3.5 h-3.5 text-blue-600" /> 📝 DOCX
                            </a>

                            <Button
                              size="sm"
                              disabled={!isComplete || isDisp}
                              onClick={() => handleDispatchRetry(t.id.toString())}
                              className="h-8 text-xs font-bold bg-orange-600 hover:bg-orange-700 text-white flex-1 md:flex-none"
                            >
                              <RefreshCw className={`w-3.5 h-3.5 mr-1 ${isDisp ? "animate-spin" : ""}`} /> 🔄 Dispatch
                            </Button>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })
          )}
        </CardContent>
      </Card>

      {/* 2. Outbound Callback Dispatch Ledger */}
      <Card className="border-slate-200 shadow-sm">
        <CardHeader className="pb-3 flex flex-row items-center justify-between">
          <CardTitle className="text-sm font-bold flex items-center gap-2">
            <Radio className="w-4 h-4 text-blue-600" />
            📤 Outbound Callback Dispatch Ledger
          </CardTitle>
          <Button variant="ghost" size="sm" onClick={fetchData} className="h-8 text-xs font-semibold">
            <RefreshCw className="w-3.5 h-3.5 mr-1" /> Refresh
          </Button>
        </CardHeader>
        <CardContent>
          {callbacks.length === 0 ? (
            <p className="text-xs text-slate-400 italic text-center py-6">No callback history recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-500 font-bold uppercase border-b border-slate-200">
                  <tr>
                    <th className="p-2.5">Timestamp</th>
                    <th className="p-2.5">Complaint #</th>
                    <th className="p-2.5">Channel / Target</th>
                    <th className="p-2.5">Status</th>
                    <th className="p-2.5">HTTP Status</th>
                    <th className="p-2.5">Response Preview</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {callbacks.map((cb, idx) => (
                    <tr key={idx} className="hover:bg-slate-50">
                      <td className="p-2.5 text-slate-400 whitespace-nowrap">
                        {cb.timestamp ? new Date(cb.timestamp).toLocaleTimeString() : "-"}
                      </td>
                      <td className="p-2.5 font-bold">{cb.complaint_number || cb.complaint_id || "-"}</td>
                      <td className="p-2.5 text-slate-700">{cb.channel || "-"}</td>
                      <td className="p-2.5">
                        <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                          cb.status === "completed" ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800"
                        }`}>
                          {cb.status || "completed"}
                        </span>
                      </td>
                      <td className="p-2.5">
                        {cb.success ? (
                          <span className="text-emerald-600 font-bold flex items-center gap-1">
                            <CheckCircle2 className="w-3.5 h-3.5" /> {cb.http_status || "HTTP 200 OK"}
                          </span>
                        ) : (
                          <span className="text-red-600 font-bold flex items-center gap-1">
                            <AlertCircle className="w-3.5 h-3.5" /> {cb.http_status || "HTTP Error"}
                          </span>
                        )}
                      </td>
                      <td className="p-2.5 text-[10px] text-slate-500 max-w-xs truncate" title={cb.response_preview}>
                        {cb.response_preview || "-"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* 3. Ingestion Simulator Sandbox */}
      <Card className="border-slate-200 shadow-sm bg-slate-50/60">
        <CardHeader className="pb-3">
          <CardTitle className="text-sm font-bold flex items-center gap-2">
            🧪 Test & Simulate OG-PRATS Ingestion Request
          </CardTitle>
          <CardDescription className="text-xs">
            Use this sandbox to simulate an inbound JSON request from OG-PRATS to test end-to-end ingestion and callbacks:
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="space-y-3">
              <div className="space-y-1">
                <label className="text-xs font-bold text-slate-700">Complaint Number</label>
                <input
                  type="text"
                  value={simCid}
                  onChange={(e) => setSimCid(e.target.value)}
                  className="w-full border border-slate-200 rounded-lg px-3 py-1.5 text-xs bg-white font-mono focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>
              <div className="space-y-1">
                <label className="text-xs font-bold text-slate-700">Job ID</label>
                <input
                  type="text"
                  value={simJob}
                  onChange={(e) => setSimJob(e.target.value)}
                  className="w-full border border-slate-200 rounded-lg px-3 py-1.5 text-xs bg-white font-mono focus:outline-none focus:ring-2 focus:ring-slate-900"
                />
              </div>
            </div>

            <div className="space-y-1">
              <label className="text-xs font-bold text-slate-700">Target URLs (one per line)</label>
              <textarea
                rows={4}
                value={simUrls}
                onChange={(e) => setSimUrls(e.target.value)}
                placeholder="https://example.com"
                className="w-full border border-slate-200 rounded-lg p-2.5 text-xs bg-white font-mono focus:outline-none focus:ring-2 focus:ring-slate-900"
              />
            </div>
          </div>

          <Button
            disabled={isSimulating}
            onClick={handleSimulateIngestion}
            className="w-full bg-slate-900 hover:bg-slate-800 text-white font-bold text-xs h-10 rounded-xl"
          >
            {isSimulating ? (
              <RefreshCw className="w-4 h-4 mr-2 animate-spin" />
            ) : (
              <Send className="w-4 h-4 mr-2" />
            )}
            🚀 Dispatch Mock Ingestion Request
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
