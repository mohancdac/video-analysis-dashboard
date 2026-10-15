import { useState, useEffect, useMemo } from "react";
import axios from "axios";
import {
  Webhook,
  CreditCard,
  Server,
  Radio,
  Search,
  Download,
  Copy,
  Check,
  ExternalLink,
  ShieldAlert,
  Loader2,
  Filter,
  CheckCircle2,
  ArrowUpRight,
  Database,
  Layers,
  Coins
} from "lucide-react";

type EndpointItem = {
  id: number;
  method: string;
  url: string;
  path: string;
  host: string;
  reg_domain: string;
  category: string;
  phase: string;
  action_trigger: string;
  status: number | string;
  recharge_slabs: string;
  aggregator_host: string;
  psp: string;
  payee_vpa: string;
  timestamp: string;
  gateway_status: string;
  source: string;
  is_payment: boolean;
};

type HostItem = {
  host: string;
  reg_domain: string;
  count: number;
  is_vendor: boolean;
  is_origin: boolean;
};

type EndpointsResponse = {
  status: "ready" | "no_data" | "unavailable";
  task_id: number;
  domain: string | null;
  target_url: string | null;
  summary: {
    total_endpoints: number;
    payment_count: number;
    auth_count: number;
    websocket_count: number;
    unique_hosts_count: number;
  };
  unique_hosts: HostItem[];
  endpoints: EndpointItem[];
};

export function ApiCaptureTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<EndpointsResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [copiedId, setCopiedId] = useState<number | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;
    setLoading(true);
    setError(null);

    const fetchEndpoints = async () => {
      try {
        const res = await axios.get(`/api/tasks/${taskId}/endpoints`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load captured endpoints");
          setLoading(false);
        }
      }
    };

    fetchEndpoints();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const copyToClipboard = (text: string, id: number) => {
    navigator.clipboard.writeText(text);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const categories = useMemo(() => {
    if (!data || !data.endpoints) return [];
    const counts: Record<string, number> = { ALL: data.endpoints.length };
    data.endpoints.forEach((ep) => {
      counts[ep.category] = (counts[ep.category] || 0) + 1;
    });
    return Object.entries(counts);
  }, [data]);

  const filteredEndpoints = useMemo(() => {
    if (!data || !data.endpoints) return [];
    return data.endpoints.filter((ep) => {
      const matchesCategory =
        selectedCategory === "ALL" || ep.category === selectedCategory;
      const q = searchQuery.toLowerCase().trim();
      const matchesSearch =
        !q ||
        ep.url.toLowerCase().includes(q) ||
        ep.path.toLowerCase().includes(q) ||
        ep.host.toLowerCase().includes(q) ||
        ep.aggregator_host.toLowerCase().includes(q) ||
        ep.recharge_slabs.toLowerCase().includes(q) ||
        ep.action_trigger.toLowerCase().includes(q) ||
        ep.phase.toLowerCase().includes(q);
      return matchesCategory && matchesSearch;
    });
  }, [data, selectedCategory, searchQuery]);

  const downloadCSV = () => {
    if (!filteredEndpoints.length) return;
    const headers = [
      "ID",
      "Method",
      "URL",
      "Host",
      "Category",
      "Aggregator Host",
      "Recharge Slabs",
      "Action Trigger",
      "Phase",
      "Status",
      "Timestamp",
    ];
    const rows = filteredEndpoints.map((ep) => [
      ep.id,
      ep.method,
      `"${ep.url.replace(/"/g, '""')}"`,
      `"${ep.host}"`,
      `"${ep.category}"`,
      `"${ep.aggregator_host}"`,
      `"${ep.recharge_slabs}"`,
      `"${ep.action_trigger.replace(/"/g, '""')}"`,
      `"${ep.phase}"`,
      ep.status,
      `"${ep.timestamp}"`,
    ]);
    const csvContent =
      "data:text/csv;charset=utf-8," +
      [headers.join(","), ...rows.map((e) => e.join(","))].join("\n");
    const encodedUri = encodeURI(csvContent);
    const link = document.createElement("a");
    link.setAttribute("href", encodedUri);
    link.setAttribute("download", `task_${taskId}_captured_endpoints.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const downloadJSON = () => {
    if (!data) return;
    const jsonStr =
      "data:text/json;charset=utf-8," +
      encodeURIComponent(JSON.stringify(data, null, 2));
    const link = document.createElement("a");
    link.setAttribute("href", jsonStr);
    link.setAttribute("download", `task_${taskId}_api_endpoints.json`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center py-24 text-slate-500">
        <Loader2 className="w-8 h-8 animate-spin text-blue-500 mb-3" />
        <p className="text-sm font-medium">Extracting captured APIs & cashier telemetry...</p>
      </div>
    );
  }

  if (error || !data || data.status === "no_data" || !data.endpoints.length) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-2xl max-w-3xl mx-auto my-12">
        <Webhook className="w-10 h-10 text-slate-400 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">
          No Captured Network Endpoints Available
        </h3>
        <p className="text-slate-500 text-sm mt-1 max-w-md mx-auto">
          {error ||
            "No background payment APIs, cashier routes, or network telemetry were recorded for this task."}
        </p>
      </div>
    );
  }

  const paymentEndpoints = data.endpoints.filter((e) => e.is_payment);
  const detectedSlabs = Array.from(
    new Set(
      paymentEndpoints
        .map((e) => e.recharge_slabs)
        .filter((s) => s && s.trim().length > 0)
    )
  );

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Metric Cards */}
      <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Total Captured APIs
            </span>
            <div className="w-8 h-8 rounded-lg bg-blue-50 dark:bg-blue-950/40 flex items-center justify-center text-blue-600 dark:text-blue-400">
              <Webhook className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold text-slate-900 dark:text-white mt-2">
            {data.summary.total_endpoints}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Across {data.summary.unique_hosts_count} unique host(s)
          </p>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Payment & Cashier APIs
            </span>
            <div className="w-8 h-8 rounded-lg bg-emerald-50 dark:bg-emerald-950/40 flex items-center justify-center text-emerald-600 dark:text-emerald-400">
              <CreditCard className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold text-emerald-600 dark:text-emerald-400 mt-2">
            {data.summary.payment_count}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Deposit gates & balance APIs
          </p>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Aggregator Hosts
            </span>
            <div className="w-8 h-8 rounded-lg bg-purple-50 dark:bg-purple-950/40 flex items-center justify-center text-purple-600 dark:text-purple-400">
              <Server className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold text-purple-600 dark:text-purple-400 mt-2">
            {data.summary.unique_hosts_count}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Gateways & backend origins
          </p>
        </div>

        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              WebSockets & Streams
            </span>
            <div className="w-8 h-8 rounded-lg bg-amber-50 dark:bg-amber-950/40 flex items-center justify-center text-amber-600 dark:text-amber-400">
              <Radio className="w-4 h-4" />
            </div>
          </div>
          <div className="text-2xl font-bold text-amber-600 dark:text-amber-400 mt-2">
            {data.summary.websocket_count}
          </div>
          <p className="text-xs text-slate-500 mt-1">
            Live odds & socket channels
          </p>
        </div>
      </div>

      {/* Financial Gateway Intelligence Highlight Banner (if payment endpoints exist) */}
      {paymentEndpoints.length > 0 && (
        <div className="bg-gradient-to-r from-emerald-950/20 via-slate-900 to-slate-900 border border-emerald-500/30 rounded-2xl p-5 shadow-sm">
          <div className="flex items-start justify-between">
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                  <Coins className="w-3.5 h-3.5" /> High-Value Financial Evidence
                </span>
                <span className="text-xs text-slate-400">
                  Target Domain: <span className="font-semibold text-white">{data.domain || "Unknown"}</span>
                </span>
              </div>
              <h3 className="text-base font-semibold text-white">
                Cashier & Payment Gateway Discovered
              </h3>
              <p className="text-xs text-slate-400 max-w-2xl">
                Background API triggers captured checkout resolutions, wallet queries, and recharge slabs.
              </p>
            </div>
            {detectedSlabs.length > 0 && (
              <div className="text-right">
                <span className="text-[11px] uppercase tracking-wider text-slate-400 font-medium">
                  Detected Slabs
                </span>
                <div className="flex flex-wrap gap-1 mt-1 justify-end">
                  {detectedSlabs[0].split(",").slice(0, 5).map((slab, i) => (
                    <span
                      key={i}
                      className="px-2 py-0.5 text-xs font-mono font-medium rounded bg-emerald-950/60 text-emerald-300 border border-emerald-500/30"
                    >
                      ₹{slab.trim()}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Action Controls & Filters */}
      <div className="flex flex-col sm:flex-row items-stretch sm:items-center justify-between gap-3">
        {/* Search */}
        <div className="relative flex-1 max-w-md">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search endpoint path, host, slabs, trigger..."
            className="w-full pl-9 pr-4 py-2 text-xs bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-lg text-slate-900 dark:text-white placeholder-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
        </div>

        {/* Export Buttons */}
        <div className="flex items-center gap-2">
          <button
            onClick={downloadCSV}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 text-slate-700 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-slate-800 transition"
          >
            <Download className="w-3.5 h-3.5" /> Export CSV
          </button>
          <button
            onClick={downloadJSON}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-blue-600 hover:bg-blue-700 text-white shadow-sm transition"
          >
            <Database className="w-3.5 h-3.5" /> Export JSON
          </button>
        </div>
      </div>

      {/* Category Filter Pills */}
      <div className="flex items-center gap-2 overflow-x-auto pb-1">
        {categories.map(([cat, count]) => {
          const isActive = selectedCategory === cat;
          return (
            <button
              key={cat}
              onClick={() => setSelectedCategory(cat)}
              className={`px-3 py-1 rounded-full text-xs font-medium whitespace-nowrap transition flex items-center gap-1.5 ${
                isActive
                  ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 shadow-sm"
                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400 hover:bg-slate-200 dark:hover:bg-slate-700"
              }`}
            >
              <span>{cat}</span>
              <span
                className={`px-1.5 py-0.2 rounded-full text-[10px] ${
                  isActive
                    ? "bg-white/20 text-white dark:bg-slate-900/20 dark:text-slate-900"
                    : "bg-slate-200 dark:bg-slate-700 text-slate-500 dark:text-slate-300"
                }`}
              >
                {count}
              </span>
            </button>
          );
        })}
      </div>

      {/* Endpoints Table */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl overflow-hidden shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 dark:bg-slate-800/60 border-b border-slate-200/80 dark:border-slate-800 text-slate-500 dark:text-slate-400 font-semibold uppercase tracking-wider text-[11px]">
              <tr>
                <th className="py-3 px-4 w-12">#</th>
                <th className="py-3 px-3 w-20">Method</th>
                <th className="py-3 px-4">Endpoint Path & Target URL</th>
                <th className="py-3 px-4">Category & Trigger</th>
                <th className="py-3 px-4">Aggregator / Host</th>
                <th className="py-3 px-3 text-center">Status</th>
                <th className="py-3 px-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
              {filteredEndpoints.map((ep) => {
                const methodColor =
                  ep.method === "POST"
                    ? "bg-blue-100 text-blue-700 dark:bg-blue-950/60 dark:text-blue-300 border-blue-200 dark:border-blue-900"
                    : ep.method === "GET"
                    ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200 dark:border-emerald-900"
                    : ep.method === "WS"
                    ? "bg-purple-100 text-purple-700 dark:bg-purple-950/60 dark:text-purple-300 border-purple-200 dark:border-purple-900"
                    : "bg-amber-100 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border-amber-200 dark:border-amber-900";

                return (
                  <tr
                    key={ep.id}
                    className={`hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition ${
                      ep.is_payment
                        ? "bg-emerald-50/20 dark:bg-emerald-950/10"
                        : ""
                    }`}
                  >
                    <td className="py-3 px-4 text-slate-400 font-mono text-[11px]">
                      {ep.id}
                    </td>

                    <td className="py-3 px-3">
                      <span
                        className={`inline-block px-2 py-0.5 rounded text-[10px] font-mono font-bold border ${methodColor}`}
                      >
                        {ep.method}
                      </span>
                    </td>

                    <td className="py-3 px-4 max-w-md">
                      <div className="font-mono text-slate-900 dark:text-slate-100 font-medium truncate">
                        {ep.path}
                      </div>
                      <div className="text-[11px] text-slate-400 truncate max-w-sm mt-0.5" title={ep.url}>
                        {ep.url}
                      </div>
                      {ep.recharge_slabs && (
                        <div className="mt-1 flex items-center gap-1.5 flex-wrap">
                          <span className="text-[10px] font-semibold text-emerald-600 dark:text-emerald-400">
                            Recharge Slabs:
                          </span>
                          <span className="text-[10px] font-mono bg-emerald-100/70 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 px-1.5 py-0.2 rounded border border-emerald-200 dark:border-emerald-900">
                            {ep.recharge_slabs}
                          </span>
                        </div>
                      )}
                    </td>

                    <td className="py-3 px-4">
                      <div className="font-semibold text-slate-800 dark:text-slate-200">
                        {ep.category}
                      </div>
                      <div className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5">
                        {ep.action_trigger || ep.phase}
                      </div>
                    </td>

                    <td className="py-3 px-4">
                      <div className="flex items-center gap-1 font-mono text-slate-700 dark:text-slate-300">
                        <span>{ep.aggregator_host || ep.host}</span>
                      </div>
                      {ep.psp && (
                        <span className="inline-block text-[10px] text-slate-400 mt-0.5">
                          PSP: <span className="font-medium text-slate-600 dark:text-slate-300">{ep.psp}</span>
                        </span>
                      )}
                    </td>

                    <td className="py-3 px-3 text-center">
                      <span className="inline-block px-2 py-0.5 rounded text-[11px] font-mono font-semibold bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
                        {ep.status}
                      </span>
                    </td>

                    <td className="py-3 px-3 text-right">
                      <div className="flex items-center justify-end gap-1">
                        <button
                          onClick={() => copyToClipboard(ep.url, ep.id)}
                          className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
                          title="Copy Full URL"
                        >
                          {copiedId === ep.id ? (
                            <Check className="w-3.5 h-3.5 text-emerald-500" />
                          ) : (
                            <Copy className="w-3.5 h-3.5" />
                          )}
                        </button>
                        <a
                          href={ep.url}
                          target="_blank"
                          rel="noreferrer"
                          className="p-1 rounded text-slate-400 hover:text-slate-700 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 transition"
                          title="Open URL in new tab"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        {filteredEndpoints.length === 0 && (
          <div className="py-12 text-center text-slate-500 text-xs">
            No endpoints matched your search filter.
          </div>
        )}
      </div>

      {/* Host Breakdown Footer */}
      {data.unique_hosts && data.unique_hosts.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200/80 dark:border-slate-800 rounded-xl p-5 shadow-sm space-y-3">
          <div className="flex items-center justify-between">
            <h4 className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
              <Server className="w-3.5 h-3.5 text-slate-400" /> Discovered Host Network Topology ({data.unique_hosts.length})
            </h4>
            <span className="text-xs text-slate-400">
              Aggregated across all captured network traces
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {data.unique_hosts.map((h, i) => (
              <span
                key={i}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs font-mono font-medium border ${
                  h.is_origin
                    ? "bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-950/60 dark:text-blue-300 dark:border-blue-900"
                    : h.is_vendor
                    ? "bg-slate-50 text-slate-600 border-slate-200 dark:bg-slate-800/60 dark:text-slate-400 dark:border-slate-800"
                    : "bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-950/60 dark:text-purple-300 dark:border-purple-900"
                }`}
              >
                <span>{h.host}</span>
                <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-white/60 dark:bg-black/30 text-slate-700 dark:text-slate-300">
                  {h.count}
                </span>
                {h.is_origin && (
                  <span className="text-[10px] font-sans font-semibold text-blue-600">Origin</span>
                )}
                {!h.is_origin && !h.is_vendor && (
                  <span className="text-[10px] font-sans font-semibold text-purple-600">Gateway</span>
                )}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
