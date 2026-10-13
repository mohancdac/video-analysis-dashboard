import { useState, useEffect } from "react";
import axios from "axios";
import {
  ShieldAlert,
  ShieldCheck,
  AlertTriangle,
  Key,
  Globe,
  Lock,
  FileCode,
  Cookie,
  Server,
  Layers,
  CheckCircle2,
  XCircle,
  AlertCircle,
  ExternalLink,
  Loader2,
  Copy,
  Check,
  ChevronDown,
  ChevronRight,
  Radio,
} from "lucide-react";

type HeaderItem = {
  header: string;
  status: "SECURE" | "MISSING" | "WEAK" | "VULNERABLE";
  severity: "INFO" | "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  score_impact: number;
  value?: string;
  description: string;
  recommendation?: string;
};

type SecretItem = {
  id: string;
  name: string;
  severity: "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
  category: string;
  description: string;
  masked_value: string;
  source_url: string;
  blob_sha256: string;
};

type CookieItem = {
  name: string;
  url: string;
  secure: boolean;
  httponly: boolean;
  samesite: string;
  missing_flags: string[];
  status: string;
};

type SiteFileItem = {
  file: string;
  url: string;
  status_code: number;
  present: boolean;
  size_bytes: number;
  note: string;
  risk: string;
};

type OwaspItem = {
  rank: number;
  title: string;
  status: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | "PASS";
  count: number;
  summary: string;
};

type SecurityReport = {
  status: string;
  message?: string;
  task_id: number;
  target_url: string;
  domain: string;
  crawled_at: string;
  security_score: number;
  security_grade: string;
  tally: {
    critical: number;
    high: number;
    high_count?: number;
    medium: number;
    low: number;
    total_issues: number;
  };
  headers_audit: {
    score: number;
    grade: string;
    headers: HeaderItem[];
    raw_headers: Record<string, string>;
  };
  secrets_detected: SecretItem[];
  attack_surface: Record<string, string[]>;
  site_files: SiteFileItem[];
  cookies_audit: CookieItem[];
  owasp_matrix: OwaspItem[];
};

export function SecurityTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<SecurityReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [activeSubTab, setActiveSubTab] = useState<"matrix" | "headers" | "attack" | "secrets" | "cookies" | "files">("matrix");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [expandedHeader, setExpandedHeader] = useState<string | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchAudit = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<SecurityReport>(`/api/tasks/${taskId}/security-audit`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.message || err?.message || "Failed to load security audit data");
          setLoading(false);
        }
      }
    };

    fetchAudit();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(id);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-emerald-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Analyzing security posture & scanning captured assets...
        </p>
      </div>
    );
  }

  if (error || !data || data.status !== "ready") {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">Security Audit Unavailable</h3>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          {data?.message || error || "No capture or security logs available for this task."}
        </p>
      </div>
    );
  }

  const gradeColor =
    data.security_grade === "A+" || data.security_grade === "A"
      ? "bg-emerald-500 text-white"
      : data.security_grade === "B"
      ? "bg-blue-500 text-white"
      : data.security_grade === "C"
      ? "bg-amber-500 text-white"
      : "bg-rose-500 text-white";

  const totalEndpoints = Object.values(data.attack_surface).reduce((acc, curr) => acc + curr.length, 0);

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Security Metric Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Security Grade & Score */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Security Posture
            </span>
            <span className={`text-xs font-bold px-2 py-0.5 rounded-full ${gradeColor}`}>
              Grade {data.security_grade}
            </span>
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">{data.security_score}</span>
            <span className="text-xs text-slate-400 font-medium">/ 100</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.security_score < 50 ? "Severe misconfigurations detected" : "Standard baseline protection"}
          </p>
        </div>

        {/* Target Domain */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Target Entity
            </span>
            <Globe className="w-4 h-4 text-slate-400" />
          </div>
          <div className="mt-3 truncate">
            <span className="text-lg font-bold text-slate-900 dark:text-white truncate block" title={data.domain}>
              {data.domain}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1 truncate">
            Target URL: {data.target_url}
          </p>
        </div>

        {/* Findings & Risk Breakdown */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Audit Findings
            </span>
            <ShieldAlert className="w-4 h-4 text-rose-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">{data.tally.total_issues}</span>
            <span className="text-xs text-slate-400 font-medium">total issues</span>
          </div>
          <div className="flex gap-1.5 mt-2">
            {data.tally.critical > 0 && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300">
                {data.tally.critical} Crit
              </span>
            )}
            {data.tally.high > 0 && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300">
                {data.tally.high} High
              </span>
            )}
            {data.tally.medium > 0 && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300">
                {data.tally.medium} Med
              </span>
            )}
            {data.tally.low > 0 && (
              <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                {data.tally.low} Low
              </span>
            )}
          </div>
        </div>

        {/* Exposed Surface Count */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Discovered Surface
            </span>
            <Layers className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">{totalEndpoints}</span>
            <span className="text-xs text-slate-400 font-medium">endpoints & routes</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.secrets_detected.length} secrets · {data.cookies_audit.length} cookies tracked
          </p>
        </div>
      </div>

      {/* Sub Navigation Bar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 dark:border-slate-800 pb-3">
        <button
          onClick={() => setActiveSubTab("matrix")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "matrix"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <ShieldAlert className="w-3.5 h-3.5" />
          Forensic Risk Matrix
        </button>

        <button
          onClick={() => setActiveSubTab("headers")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "headers"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <Lock className="w-3.5 h-3.5" />
          Security Headers & Server
        </button>

        <button
          onClick={() => setActiveSubTab("attack")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "attack"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <Radio className="w-3.5 h-3.5" />
          Attack Surface & Endpoints ({totalEndpoints})
        </button>

        <button
          onClick={() => setActiveSubTab("secrets")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "secrets"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <Key className="w-3.5 h-3.5" />
          Hardcoded Secrets ({data.secrets_detected.length})
        </button>

        <button
          onClick={() => setActiveSubTab("cookies")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "cookies"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <Cookie className="w-3.5 h-3.5" />
          Cookie Security ({data.cookies_audit.length})
        </button>

        <button
          onClick={() => setActiveSubTab("files")}
          className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs font-medium transition-colors ${
            activeSubTab === "files"
              ? "bg-slate-900 text-white dark:bg-slate-100 dark:text-slate-900 shadow-sm"
              : "text-slate-600 hover:text-slate-900 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          }`}
        >
          <FileCode className="w-3.5 h-3.5" />
          Site Files & Exposure ({data.site_files.length})
        </button>
      </div>

      {/* Tab 1: Forensic Risk Matrix (OWASP & Top 10 Notebook Mapping) */}
      {activeSubTab === "matrix" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-slate-100 dark:border-slate-800 pb-4">
            <div>
              <h3 className="text-base font-semibold text-slate-900 dark:text-white">
                Forensic Security Matrix (Top 10 Forensic Risks)
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Evaluated passively against HTTP traces, DOM scripts, response headers, and storage state.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                  <th className="py-3 px-3 w-12 text-center">#</th>
                  <th className="py-3 px-3">Risk Category</th>
                  <th className="py-3 px-3 w-28 text-center">Status</th>
                  <th className="py-3 px-3 w-24 text-center">Occurrences</th>
                  <th className="py-3 px-3">Forensic Finding & Observation</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800 text-xs">
                {data.owasp_matrix.map((item) => (
                  <tr key={item.rank} className="hover:bg-slate-50 dark:hover:bg-slate-800/50 transition-colors">
                    <td className="py-3 px-3 text-center font-mono font-bold text-slate-400">{item.rank}</td>
                    <td className="py-3 px-3 font-semibold text-slate-900 dark:text-white">{item.title}</td>
                    <td className="py-3 px-3 text-center">
                      <span
                        className={`inline-block text-[10px] font-bold px-2 py-0.5 rounded-full ${
                          item.status === "CRITICAL"
                            ? "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300"
                            : item.status === "HIGH"
                            ? "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"
                            : item.status === "MEDIUM"
                            ? "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"
                            : item.status === "LOW"
                            ? "bg-blue-100 text-blue-700 dark:bg-blue-900/40 dark:text-blue-300"
                            : "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
                        }`}
                      >
                        {item.status}
                      </span>
                    </td>
                    <td className="py-3 px-3 text-center font-mono text-slate-600 dark:text-slate-400">
                      {item.count}
                    </td>
                    <td className="py-3 px-3 text-slate-600 dark:text-slate-300">{item.summary}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Tab 2: Security Headers & Server Information Disclosure */}
      {activeSubTab === "headers" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
          <div className="border-b border-slate-100 dark:border-slate-800 pb-4">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              HTTP Security Headers & Infrastructure Defense
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Audited against browser baseline protection standards (CSP, HSTS, XFO, MIME, CORS).
            </p>
          </div>

          <div className="space-y-3">
            {data.headers_audit.headers.map((h, idx) => (
              <div
                key={idx}
                className="border border-slate-200 dark:border-slate-800 rounded-xl p-4 transition-all bg-slate-50/50 dark:bg-slate-800/30"
              >
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {h.status === "SECURE" ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
                    ) : h.status === "MISSING" ? (
                      <XCircle className="w-4 h-4 text-rose-500 shrink-0" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-amber-500 shrink-0" />
                    )}
                    <span className="font-mono text-sm font-bold text-slate-900 dark:text-white">{h.header}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    {h.score_impact < 0 && (
                      <span className="text-[11px] font-mono font-semibold text-rose-600 dark:text-rose-400">
                        {h.score_impact} pts
                      </span>
                    )}
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        h.status === "SECURE"
                          ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
                          : h.status === "MISSING"
                          ? "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"
                          : "bg-amber-100 text-amber-700 dark:bg-amber-900/40 dark:text-amber-300"
                      }`}
                    >
                      {h.status}
                    </span>
                  </div>
                </div>

                <p className="text-xs text-slate-600 dark:text-slate-300 mt-2">{h.description}</p>

                {h.value && (
                  <div className="mt-2 p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded font-mono text-[11px] text-slate-700 dark:text-slate-300 break-all">
                    {h.value}
                  </div>
                )}

                {h.recommendation && (
                  <div className="mt-2 text-[11px] text-indigo-600 dark:text-indigo-400 font-medium">
                    Recommendation: {h.recommendation}
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 3: Attack Surface & Discovered Endpoints */}
      {activeSubTab === "attack" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-6">
          <div className="border-b border-slate-100 dark:border-slate-800 pb-4">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Discovered Attack Surface & Exposed Routes
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              API routes, management interfaces, payment portals, and WebSockets identified in network traffic and client scripts.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {Object.entries(data.attack_surface).map(([category, endpoints]) => (
              <div
                key={category}
                className="border border-slate-200 dark:border-slate-800 rounded-xl p-4 bg-slate-50/50 dark:bg-slate-800/30 space-y-3"
              >
                <div className="flex items-center justify-between border-b border-slate-200/60 dark:border-slate-700 pb-2">
                  <span className="text-xs font-bold text-slate-900 dark:text-white">{category}</span>
                  <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300">
                    {endpoints.length} found
                  </span>
                </div>

                {endpoints.length === 0 ? (
                  <p className="text-xs text-slate-400 italic">No routes identified in this category.</p>
                ) : (
                  <ul className="space-y-1.5 max-h-64 overflow-y-auto pr-1">
                    {endpoints.map((ep, i) => (
                      <li
                        key={i}
                        className="text-[11px] font-mono text-slate-700 dark:text-slate-300 bg-white dark:bg-slate-900 p-1.5 rounded border border-slate-200/60 dark:border-slate-800 break-all"
                      >
                        {ep}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Tab 4: Hardcoded Secrets & Leaked Credentials */}
      {activeSubTab === "secrets" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
          <div className="border-b border-slate-100 dark:border-slate-800 pb-4">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Hardcoded Secrets & API Keys Scanner
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Scans client-side JavaScript, JSON, and HTML blobs for cloud credentials, payment keys, and bot tokens.
            </p>
          </div>

          {data.secrets_detected.length === 0 ? (
            <div className="p-8 text-center bg-slate-50 dark:bg-slate-800/30 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
              <CheckCircle2 className="w-8 h-8 text-emerald-500 mx-auto mb-2" />
              <h4 className="text-sm font-semibold text-slate-900 dark:text-white">No Hardcoded Secrets Detected</h4>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
                Static client bundles do not contain obvious AWS, Google Cloud, or payment gateway private keys.
              </p>
            </div>
          ) : (
            <div className="space-y-3">
              {data.secrets_detected.map((s, i) => (
                <div
                  key={i}
                  className="border border-slate-200 dark:border-slate-800 rounded-xl p-4 bg-slate-50/50 dark:bg-slate-800/30 space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Key className="w-4 h-4 text-purple-500" />
                      <span className="text-xs font-bold text-slate-900 dark:text-white">{s.name}</span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300">
                        {s.category}
                      </span>
                    </div>
                    <span
                      className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                        s.severity === "CRITICAL"
                          ? "bg-purple-100 text-purple-700 dark:bg-purple-900/40 dark:text-purple-300"
                          : "bg-rose-100 text-rose-700 dark:bg-rose-900/40 dark:text-rose-300"
                      }`}
                    >
                      {s.severity}
                    </span>
                  </div>

                  <p className="text-xs text-slate-600 dark:text-slate-300">{s.description}</p>

                  <div className="flex items-center justify-between gap-2 p-2 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded font-mono text-xs">
                    <span className="text-slate-900 dark:text-white font-bold">{s.masked_value}</span>
                    <button
                      onClick={() => copyToClipboard(s.masked_value, `secret-${i}`)}
                      className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 p-1 rounded"
                    >
                      {copiedKey === `secret-${i}` ? <Check className="w-3.5 h-3.5 text-emerald-500" /> : <Copy className="w-3.5 h-3.5" />}
                    </button>
                  </div>

                  <div className="text-[11px] text-slate-400 truncate">
                    Found in script: <span className="font-mono">{s.source_url}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Tab 5: Cookies & Session Storage Posture */}
      {activeSubTab === "cookies" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
          <div className="border-b border-slate-100 dark:border-slate-800 pb-4">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Cookie Security & Session Flags Audit
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Audits Set-Cookie headers for HttpOnly (XSS defense), Secure (TLS only), and SameSite (CSRF defense).
            </p>
          </div>

          {data.cookies_audit.length === 0 ? (
            <p className="text-xs text-slate-500 italic p-4 text-center">No cookies were set during the crawl session.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800 text-[11px] font-semibold text-slate-400 uppercase tracking-wider">
                    <th className="py-3 px-3">Cookie Name</th>
                    <th className="py-3 px-3 w-24 text-center">HttpOnly</th>
                    <th className="py-3 px-3 w-24 text-center">Secure</th>
                    <th className="py-3 px-3 w-28 text-center">SameSite</th>
                    <th className="py-3 px-3">Missing Security Flags</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {data.cookies_audit.map((c, i) => (
                    <tr key={i} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                      <td className="py-3 px-3 font-mono font-bold text-slate-900 dark:text-white">{c.name}</td>
                      <td className="py-3 px-3 text-center">
                        {c.httponly ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-500 mx-auto" />
                        ) : (
                          <XCircle className="w-4 h-4 text-rose-500 mx-auto" />
                        )}
                      </td>
                      <td className="py-3 px-3 text-center">
                        {c.secure ? (
                          <CheckCircle2 className="w-4 h-4 text-emerald-500 mx-auto" />
                        ) : (
                          <XCircle className="w-4 h-4 text-rose-500 mx-auto" />
                        )}
                      </td>
                      <td className="py-3 px-3 text-center font-mono text-slate-600 dark:text-slate-300">
                        {c.samesite}
                      </td>
                      <td className="py-3 px-3">
                        {c.missing_flags.length > 0 ? (
                          <span className="text-[11px] font-semibold text-rose-600 dark:text-rose-400">
                            Missing: {c.missing_flags.join(", ")}
                          </span>
                        ) : (
                          <span className="text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
                            Fully Protected
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* Tab 6: Site Files & Exposure */}
      {activeSubTab === "files" && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-sm space-y-4">
          <div className="border-b border-slate-100 dark:border-slate-800 pb-4">
            <h3 className="text-base font-semibold text-slate-900 dark:text-white">
              Standard Site Files & Security Exposure
            </h3>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
              Accessibility checks for robots.txt, security.txt, sitemap.xml, and mobile app association manifests.
            </p>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {data.site_files.map((file, i) => (
              <div
                key={i}
                className="border border-slate-200 dark:border-slate-800 rounded-xl p-4 bg-slate-50/50 dark:bg-slate-800/30 space-y-2"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs font-bold text-slate-900 dark:text-white">{file.file}</span>
                  <span
                    className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                      file.present
                        ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-900/40 dark:text-emerald-300"
                        : "bg-slate-200 text-slate-600 dark:bg-slate-700 dark:text-slate-400"
                    }`}
                  >
                    HTTP {file.status_code || 404}
                  </span>
                </div>
                <p className="text-xs text-slate-600 dark:text-slate-300">{file.note}</p>
                {file.present && (
                  <div className="text-[10px] text-slate-400 font-mono">
                    Size: {(file.size_bytes / 1024).toFixed(1)} KB
                  </div>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
