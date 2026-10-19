import { useState, useEffect } from "react";
import axios from "axios";
import {
  Smartphone,
  Download,
  ShieldAlert,
  Hash,
  ExternalLink,
  Copy,
  Check,
  Loader2,
  AlertCircle,
  FileCode2,
  Cloud,
  CheckCircle2,
  HardDrive,
  ShieldCheck,
  AlertTriangle,
  Globe,
  Key,
  Radio,
  CreditCard,
  Send,
  Eye,
  Layers,
  Lock,
  Code,
  Search,
  FileText,
  ChevronDown,
  ChevronUp,
  Cpu,
  BadgeAlert,
  Terminal,
  Activity,
  Award
} from "lucide-react";

interface DangerousPermission {
  permission: string;
  label: string;
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | string;
  risk: string;
  cwe?: string;
}

interface ForensicRedFlag {
  severity: "CRITICAL" | "HIGH" | "MEDIUM" | "LOW" | string;
  title: string;
  description: string;
  cwe?: string;
}

interface SigningCert {
  signature_scheme: string;
  subject: Record<string, string>;
  subject_dn: string;
  issuer: Record<string, string>;
  issuer_dn: string;
  serial_number: string;
  valid_from: string;
  valid_to: string;
  is_expired: boolean;
  is_debug: boolean;
  sha256_fingerprint: string;
  sha1_fingerprint: string;
}

interface ApkAnalysis {
  status: string;
  filename: string;
  file_size_bytes: number;
  file_size_mb: number;
  sha256: string;
  md5: string;
  analyzed_at: string;
  package_name?: string;
  app_name?: string;
  version_name?: string;
  version_code?: number;
  min_sdk?: number;
  min_sdk_label?: string;
  target_sdk?: number;
  target_sdk_label?: string;
  compile_sdk?: number;
  main_activity?: string;
  permissions: string[];
  dangerous_permissions: DangerousPermission[];
  activities_count: number;
  services_count: number;
  receivers_count: number;
  providers_count: number;
  components?: {
    activities?: { name: string; label?: string; exported?: boolean }[];
    services?: { name: string; exported?: boolean }[];
    receivers?: { name: string; exported?: boolean }[];
    providers?: { name: string; exported?: boolean }[];
  };
  certificate?: SigningCert | null;
  native_libraries: string[];
  native_architectures: string[];
  detected_game_engines: string[];
  detected_payment_gateways: string[];
  extracted_endpoints: string[];
  extracted_upis: string[];
  extracted_telegrams: string[];
  extracted_whatsapps: string[];
  hardcoded_secrets: { type: string; value: string; cwe?: string }[];
  risk_score: number;
  risk_level: "CRITICAL_RISK" | "HIGH_RISK" | "MEDIUM_RISK" | "LOW_RISK" | string;
  forensic_red_flags: ForensicRedFlag[];
  raw_manifest_xml?: string;
}

interface ApkItem {
  filename: string;
  url: string;
  webpage_url?: string;
  source: string;
  trigger_type?: string;
  trigger_instruction?: string;
  sha256?: string;
  md5?: string;
  size_mb?: number;
  size_bytes?: number;
  local_path?: string;
  file_available?: boolean;
  download_route?: string;
  timestamp?: string;
  analysis?: ApkAnalysis;
}

interface ApkData {
  status: string;
  task_id: number;
  domain: string;
  total_apks: number;
  apks: ApkItem[];
  active_downloads: any[];
}

export function ApkTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<ApkData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  // Active sub-tab state for each APK item
  const [activeSubTab, setActiveSubTab] = useState<{ [apkIdx: number]: string }>({});
  // Filter for permissions tab
  const [permFilter, setPermFilter] = useState<{ [apkIdx: number]: string }>({});
  const [permSearch, setPermSearch] = useState<{ [apkIdx: number]: string }>({});
  // Endpoint search
  const [endpointSearch, setEndpointSearch] = useState<{ [apkIdx: number]: string }>({});

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchApks = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<ApkData>(`/api/tasks/${taskId}/apks`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load APK forensics");
          setLoading(false);
        }
      }
    };

    fetchApks();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(id);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const getSubTab = (idx: number) => activeSubTab[idx] || "overview";
  const setSubTab = (idx: number, tab: string) => {
    setActiveSubTab((prev) => ({ ...prev, [idx]: tab }));
  };

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-20 space-y-4">
        <Loader2 className="w-10 h-10 animate-spin text-emerald-500" />
        <div className="text-center space-y-1">
          <p className="text-sm font-semibold text-slate-800 dark:text-slate-200">
            Decompiling & Auditing Harvested Mobile Packages
          </p>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Parsing AndroidManifest.xml, Dalvik Executables (DEX), certificates, and C2 endpoints...
          </p>
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">APK Forensics Unavailable</h3>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          {error || "No APK captures available for this investigation task."}
        </p>
      </div>
    );
  }

  const apks = data.apks || [];
  const totalSizeBytes = apks.reduce((acc, curr) => acc + (curr.size_bytes || 0), 0);
  const totalSizeMb = (totalSizeBytes / (1024 * 1024)).toFixed(1);

  // Aggregated forensic metrics across all APKs
  const totalDangerousPerms = apks.reduce((acc, a) => acc + (a.analysis?.dangerous_permissions?.length || 0), 0);
  const totalEndpoints = apks.reduce((acc, a) => acc + (a.analysis?.extracted_endpoints?.length || 0), 0);
  const totalRedFlags = apks.reduce((acc, a) => acc + (a.analysis?.forensic_red_flags?.length || 0), 0);

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Metric Dashboard */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total APKs */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Harvested APKs
            </span>
            <Smartphone className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {data.total_apks}
            </span>
            <span className="text-xs text-slate-400 font-medium">binaries</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.total_apks > 0 ? "Bypassing Google Play Store" : "No sideloads detected"}
          </p>
        </div>

        {/* Total Package Payload */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Storage Payload
            </span>
            <HardDrive className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {totalSizeMb}
            </span>
            <span className="text-xs text-slate-400 font-medium">MB</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {apks.filter((a) => a.file_available).length} files archived locally
          </p>
        </div>

        {/* Dangerous Permissions Detected */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Critical Permissions
            </span>
            <ShieldAlert className="w-4 h-4 text-rose-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-rose-600 dark:text-rose-400">
              {totalDangerousPerms}
            </span>
            <span className="text-xs text-slate-400 font-medium">abuse vectors</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {totalDangerousPerms > 0 ? "SMS, overlay & location access" : "Standard Android privileges"}
          </p>
        </div>

        {/* C2 & Endpoints Discovered */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Extracted Endpoints
            </span>
            <Globe className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-indigo-600 dark:text-indigo-400">
              {totalEndpoints}
            </span>
            <span className="text-xs text-slate-400 font-medium">C2 & API URLs</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            DEX bytecode strings parsed
          </p>
        </div>
      </div>

      {/* APK Evidence List */}
      {apks.length > 0 ? (
        <div className="space-y-6">
          <div className="flex items-center justify-between">
            <div>
              <h3 className="font-bold text-slate-900 dark:text-white text-base">
                Mobile Binary Static Forensics & Vulnerability Audit
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Target Platform: <strong className="text-slate-800 dark:text-slate-200">{data.domain}</strong> · Real AXML & DEX Bytecode Analysis
              </p>
            </div>
            <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              {apks.length} {apks.length === 1 ? "Package Inspected" : "Packages Inspected"}
            </span>
          </div>

          <div className="grid grid-cols-1 gap-6">
            {apks.map((apk, idx) => {
              const analysis = apk.analysis;
              const subTab = getSubTab(idx);
              const pFilter = permFilter[idx] || "all";
              const pSearch = (permSearch[idx] || "").toLowerCase();
              const eSearch = (endpointSearch[idx] || "").toLowerCase();

              const dangerousPerms = analysis?.dangerous_permissions || [];
              const allPerms = analysis?.permissions || [];
              const endpoints = (analysis?.extracted_endpoints || []).filter((e) =>
                eSearch ? e.toLowerCase().includes(eSearch) : true
              );
              const redFlags = analysis?.forensic_red_flags || [];
              const cert = analysis?.certificate;

              const filteredPerms = allPerms.filter((p) => {
                if (pSearch && !p.toLowerCase().includes(pSearch)) return false;
                const isDang = dangerousPerms.some((dp) => dp.permission === p);
                if (pFilter === "dangerous") return isDang;
                if (pFilter === "standard") return !isDang;
                return true;
              });

              // Badge colors based on risk
              const riskColor =
                analysis?.risk_level === "CRITICAL_RISK"
                  ? "bg-rose-500/10 text-rose-600 dark:text-rose-400 border-rose-200 dark:border-rose-900"
                  : analysis?.risk_level === "HIGH_RISK"
                  ? "bg-amber-500/10 text-amber-600 dark:text-amber-400 border-amber-200 dark:border-amber-900"
                  : analysis?.risk_level === "MEDIUM_RISK"
                  ? "bg-blue-500/10 text-blue-600 dark:text-blue-400 border-blue-200 dark:border-blue-900"
                  : "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 border-emerald-200 dark:border-emerald-900";

              return (
                <div
                  key={idx}
                  className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl shadow-xs overflow-hidden"
                >
                  {/* Card Header & App Identity Banner */}
                  <div className="p-6 border-b border-slate-100 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-800/20">
                    <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
                      {/* Left: App Identity */}
                      <div className="flex items-start gap-4">
                        <div className="w-14 h-14 rounded-2xl bg-gradient-to-br from-emerald-500 to-teal-700 flex items-center justify-center text-white shadow-md shadow-emerald-500/10 shrink-0">
                          <Smartphone className="w-7 h-7" />
                        </div>
                        <div className="space-y-1">
                          <div className="flex flex-wrap items-center gap-2">
                            <h4 className="text-lg font-bold text-slate-900 dark:text-white">
                              {analysis?.app_name || apk.filename.replace(/^\d+_/, "").replace(".apk", "")}
                            </h4>
                            {analysis?.risk_level && (
                              <span
                                className={`text-[11px] font-bold px-2.5 py-0.5 rounded-full border ${riskColor} flex items-center gap-1`}
                              >
                                <AlertTriangle className="w-3 h-3" />
                                {analysis.risk_level.replace("_", " ")} ({analysis.risk_score}/100)
                              </span>
                            )}
                            <span className="text-[11px] font-semibold px-2 py-0.5 rounded-full bg-slate-200/70 dark:bg-slate-800 text-slate-700 dark:text-slate-300">
                              {apk.source || "Discovered Sideload"}
                            </span>
                          </div>

                          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-500 dark:text-slate-400 font-mono">
                            <span>Package: <strong className="text-slate-800 dark:text-slate-200 font-semibold">{analysis?.package_name || "Unknown"}</strong></span>
                            <span>•</span>
                            <span>Version: <strong className="text-slate-800 dark:text-slate-200">{analysis?.version_name || "1.0"}</strong> (Code: {analysis?.version_code || 1})</span>
                            <span>•</span>
                            <span>Target: <strong className="text-slate-800 dark:text-slate-200">{analysis?.target_sdk_label || `API ${analysis?.target_sdk || "?"}`}</strong></span>
                          </div>

                          {apk.webpage_url && (
                            <div className="flex items-center gap-1.5 text-xs text-indigo-600 dark:text-indigo-400 font-sans pt-0.5">
                              <Globe className="w-3.5 h-3.5 shrink-0" />
                              <span className="text-slate-500 dark:text-slate-400">Download Page:</span>
                              <a
                                href={apk.webpage_url}
                                target="_blank"
                                rel="noreferrer"
                                className="font-mono hover:underline font-semibold flex items-center gap-1 truncate max-w-sm sm:max-w-md"
                                title={`Website download webpage: ${apk.webpage_url}`}
                              >
                                {apk.webpage_url}
                                <ExternalLink className="w-3 h-3 shrink-0 opacity-80" />
                              </a>
                            </div>
                          )}

                          {/* Sideload Delivery Vector & Investigator Guide Banner */}
                          <div className={`mt-2 p-2.5 rounded-xl border text-xs flex items-start gap-2 ${
                            apk.trigger_type === "popup_modal"
                              ? "bg-amber-50/80 dark:bg-amber-950/20 border-amber-200 dark:border-amber-900/50 text-amber-900 dark:text-amber-200"
                              : "bg-blue-50/80 dark:bg-blue-950/20 border-blue-200 dark:border-blue-900/50 text-blue-900 dark:text-blue-200"
                          }`}>
                            <AlertCircle className={`w-3.5 h-3.5 shrink-0 mt-0.5 ${
                              apk.trigger_type === "popup_modal" ? "text-amber-600 dark:text-amber-400" : "text-blue-600 dark:text-blue-400"
                            }`} />
                            <div className="space-y-0.5 leading-snug">
                              <div className="flex flex-wrap items-center gap-1.5 font-bold">
                                <span>APK Trigger Vector:</span>
                                <span className="font-semibold underline decoration-dotted">
                                  {apk.trigger_type === "popup_modal" ? "Mobile / Popup Modal Dialog" : (apk.trigger_type === "download_subpage" ? "Dedicated Download Webpage" : "On-Page Header/Widget")}
                                </span>
                                <span className="text-[10px] font-mono font-normal px-1.5 py-0.2 rounded-sm bg-black/5 dark:bg-white/10">
                                  source: {apk.source}
                                </span>
                              </div>
                              <p className="text-[11px] opacity-90">
                                {apk.trigger_instruction || "Open the webpage above to view the app promotion and download triggers."}
                              </p>
                            </div>
                          </div>
                        </div>
                      </div>

                      {/* Right: Action Buttons */}
                      <div className="flex flex-wrap items-center gap-2 self-start lg:self-center">
                        {/* Primary Button: Open the Website Webpage where the APK is hosted / downloaded */}
                        {(apk.webpage_url || apk.url) && (
                          <a
                            href={apk.webpage_url || apk.url}
                            target="_blank"
                            rel="noreferrer"
                            className="bg-indigo-600 hover:bg-indigo-700 text-white font-semibold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-xs"
                            title={`Open the website webpage where this app is hosted: ${apk.webpage_url || apk.url}`}
                          >
                            <Globe className="w-3.5 h-3.5" />
                            Download Webpage <ExternalLink className="w-3 h-3 opacity-80" />
                          </a>
                        )}

                        {/* Preserved Local Archive Download */}
                        {apk.download_route && (
                          <a
                            href={apk.download_route}
                            download={apk.filename}
                            className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-2 rounded-xl flex items-center gap-1.5 transition-colors shadow-xs"
                            title={`Download archived binary file: ${apk.filename}`}
                          >
                            <Download className="w-3.5 h-3.5" />
                            Download Binary ({apk.size_mb ? `${apk.size_mb} MB` : "APK"})
                          </a>
                        )}

                        {/* Direct CDN Binary Link */}
                        {apk.url && apk.url !== apk.webpage_url && (
                          <a
                            href={apk.url}
                            target="_blank"
                            rel="noreferrer"
                            className="bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 border border-slate-200/80 dark:border-slate-700 text-xs px-3 py-2 rounded-xl flex items-center gap-1 font-medium transition-colors"
                            title={`Direct CDN Binary Download URL: ${apk.url}`}
                          >
                            <Cloud className="w-3.5 h-3.5 text-slate-400" />
                            CDN Link <ExternalLink className="w-3 h-3 opacity-70" />
                          </a>
                        )}
                      </div>
                    </div>

                    {/* Quick Forensic Attribution Strip */}
                    <div className="mt-4 pt-4 border-t border-slate-200/60 dark:border-slate-800/60 grid grid-cols-2 md:grid-cols-4 gap-3 text-xs">
                      <div>
                        <span className="text-[11px] text-slate-400 block">SHA-256 Checksum</span>
                        <div className="font-mono text-slate-800 dark:text-slate-200 truncate flex items-center gap-1">
                          <span title={apk.sha256}>{apk.sha256 ? `${apk.sha256.slice(0, 14)}...` : "None"}</span>
                          {apk.sha256 && (
                            <button
                              onClick={() => copyToClipboard(apk.sha256!, `sha_${idx}`)}
                              className="text-slate-400 hover:text-slate-600 ml-1"
                            >
                              {copiedKey === `sha_${idx}` ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                            </button>
                          )}
                        </div>
                      </div>

                      <div>
                        <span className="text-[11px] text-slate-400 block">Signer Jurisdiction / Country</span>
                        <span className="font-medium text-slate-800 dark:text-slate-200 truncate block">
                          {cert?.subject?.localityName || cert?.subject?.countryName || cert?.subject?.organizationName ? (
                            `${cert.subject.localityName || ""}, ${cert.subject.countryName || ""}`.trim().replace(/^,/, "")
                          ) : (
                            <span className="text-slate-400">Self-Signed / Private</span>
                          )}
                        </span>
                      </div>

                      <div>
                        <span className="text-[11px] text-slate-400 block">Detected Engines & Tech</span>
                        <span className="font-medium text-slate-800 dark:text-slate-200 truncate block">
                          {analysis?.detected_game_engines?.length
                            ? analysis.detected_game_engines.join(", ")
                            : "Native Android (Java/Kotlin)"}
                        </span>
                      </div>

                      <div>
                        <span className="text-[11px] text-slate-400 block">Signature Scheme</span>
                        <span className="font-medium text-slate-800 dark:text-slate-200">
                          APK Scheme {cert?.signature_scheme?.toUpperCase() || "v1"} {cert?.is_debug ? "· Debug Key ⚠️" : "· Production"}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Navigation Sub-Tabs (Just like apkauditor.com) */}
                  <div className="flex items-center gap-1 px-6 border-b border-slate-200 dark:border-slate-800 bg-slate-50/80 dark:bg-slate-900/40 overflow-x-auto text-xs font-semibold">
                    {[
                      { id: "overview", label: "Overview & Red Flags", count: redFlags.length, icon: ShieldAlert },
                      { id: "permissions", label: "Permissions Audit", count: allPerms.length, icon: Lock },
                      { id: "endpoints", label: "C2 & Endpoints", count: endpoints.length, icon: Globe },
                      { id: "financial", label: "Banking & Syndicates", count: (analysis?.extracted_upis?.length || 0) + (analysis?.extracted_telegrams?.length || 0), icon: CreditCard },
                      { id: "certificate", label: "Signing Certificate", count: cert ? 1 : 0, icon: Award },
                      { id: "manifest", label: "AndroidManifest.xml", count: null, icon: Code }
                    ].map((tab) => {
                      const Icon = tab.icon;
                      const isActive = subTab === tab.id;
                      return (
                        <button
                          key={tab.id}
                          onClick={() => setSubTab(idx, tab.id)}
                          className={`py-3 px-3.5 border-b-2 flex items-center gap-2 whitespace-nowrap transition-colors ${
                            isActive
                              ? "border-emerald-600 text-emerald-700 dark:text-emerald-400 dark:border-emerald-500 bg-white dark:bg-slate-900 shadow-2xs"
                              : "border-transparent text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
                          }`}
                        >
                          <Icon className="w-3.5 h-3.5" />
                          <span>{tab.label}</span>
                          {tab.count !== null && (
                            <span
                              className={`text-[10px] font-bold px-1.5 py-0.2 rounded-full ${
                                isActive
                                  ? "bg-emerald-100 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300"
                                  : "bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-400"
                              }`}
                            >
                              {tab.count}
                            </span>
                          )}
                        </button>
                      );
                    })}
                  </div>

                  {/* Sub-Tab Contents */}
                  <div className="p-6">
                    {/* 1. OVERVIEW & RED FLAGS */}
                    {subTab === "overview" && (
                      <div className="space-y-6">
                        {/* Critical Red Flags Box */}
                        {redFlags.length > 0 ? (
                          <div className="space-y-3">
                            <div className="flex items-center justify-between">
                              <h5 className="font-bold text-slate-900 dark:text-white text-sm flex items-center gap-1.5">
                                <AlertTriangle className="w-4 h-4 text-rose-500" />
                                Forensic Red Flags & Abuse Indicators ({redFlags.length})
                              </h5>
                              <span className="text-xs text-slate-500">
                                Mapped to OWASP Mobile Top 10 & CWE Standards
                              </span>
                            </div>

                            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                              {redFlags.map((rf, rIdx) => {
                                const isCrit = rf.severity === "CRITICAL";
                                return (
                                  <div
                                    key={rIdx}
                                    className={`p-4 rounded-xl border ${
                                      isCrit
                                        ? "bg-rose-50/60 dark:bg-rose-950/20 border-rose-200 dark:border-rose-900/60"
                                        : "bg-amber-50/60 dark:bg-amber-950/20 border-amber-200 dark:border-amber-900/60"
                                    } space-y-1.5`}
                                  >
                                    <div className="flex items-center justify-between">
                                      <span
                                        className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                                          isCrit
                                            ? "bg-rose-200/70 dark:bg-rose-900/60 text-rose-800 dark:text-rose-300"
                                            : "bg-amber-200/70 dark:bg-amber-900/60 text-amber-800 dark:text-amber-300"
                                        }`}
                                      >
                                        {rf.severity}
                                      </span>
                                      {rf.cwe && (
                                        <span className="text-[10px] font-mono text-slate-500 dark:text-slate-400">
                                          {rf.cwe}
                                        </span>
                                      )}
                                    </div>
                                    <h6 className="font-bold text-slate-900 dark:text-white text-xs">
                                      {rf.title}
                                    </h6>
                                    <p className="text-xs text-slate-600 dark:text-slate-400 leading-relaxed">
                                      {rf.description}
                                    </p>
                                  </div>
                                );
                              })}
                            </div>
                          </div>
                        ) : (
                          <div className="p-4 bg-emerald-50 dark:bg-emerald-950/20 border border-emerald-200 dark:border-emerald-900 rounded-xl flex items-center gap-2 text-xs text-emerald-800 dark:text-emerald-300 font-medium">
                            <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                            No critical malware or permission hijacking flags detected in this binary.
                          </div>
                        )}

                        {/* Package Architecture Specs Table */}
                        <div className="space-y-3">
                          <h5 className="font-bold text-slate-900 dark:text-white text-sm flex items-center gap-1.5">
                            <Terminal className="w-4 h-4 text-slate-500" />
                            Package Technical Specifications
                          </h5>
                          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Activities</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                {analysis?.activities_count || 0}
                              </span>
                            </div>
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Services</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                {analysis?.services_count || 0}
                              </span>
                            </div>
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Receivers</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                {analysis?.receivers_count || 0}
                              </span>
                            </div>
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Content Providers</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                {analysis?.providers_count || 0}
                              </span>
                            </div>
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Min SDK</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                API {analysis?.min_sdk || "14"}
                              </span>
                            </div>
                            <div className="p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60">
                              <span className="text-slate-400 block text-[11px]">Target SDK</span>
                              <span className="font-bold text-slate-800 dark:text-slate-200 text-sm mt-0.5 block">
                                API {analysis?.target_sdk || "34"}
                              </span>
                            </div>
                          </div>
                        </div>

                        {/* Native Architectures (.so) */}
                        {analysis?.native_architectures && analysis.native_architectures.length > 0 && (
                          <div className="space-y-2">
                            <span className="text-xs font-bold text-slate-800 dark:text-slate-200 flex items-center gap-1.5">
                              <Cpu className="w-3.5 h-3.5 text-slate-400" /> Compiled Native Architectures:
                            </span>
                            <div className="flex flex-wrap gap-1.5">
                              {analysis.native_architectures.map((arch, aIdx) => (
                                <span
                                  key={aIdx}
                                  className="font-mono text-xs px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 font-semibold border border-slate-200 dark:border-slate-700"
                                >
                                  {arch}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Website Distribution & Hosting Provenance */}
                        <div className="p-4 rounded-xl bg-slate-50 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-700/80 space-y-3">
                          <h6 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
                            <Globe className="w-3.5 h-3.5 text-indigo-500" />
                            Website Hosting & Sideload Distribution Provenance
                          </h6>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                            <div className="space-y-1.5 p-3 rounded-lg bg-white dark:bg-slate-900/60 border border-slate-200/60 dark:border-slate-800">
                              <span className="text-slate-400 block text-[11px] font-semibold uppercase tracking-wider">Website Download Webpage</span>
                              <div className="flex items-center gap-1.5">
                                <a
                                  href={apk.webpage_url || apk.url}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="text-indigo-600 dark:text-indigo-400 hover:underline font-mono text-xs break-all flex items-center gap-1 font-semibold"
                                >
                                  {apk.webpage_url || apk.url}
                                  <ExternalLink className="w-3 h-3 shrink-0" />
                                </a>
                              </div>
                              <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                                The landing page on the operator website hosting or serving the app download
                              </span>
                            </div>

                            <div className="space-y-1.5 p-3 rounded-lg bg-white dark:bg-slate-900/60 border border-slate-200/60 dark:border-slate-800">
                              <span className="text-slate-400 block text-[11px] font-semibold uppercase tracking-wider">Direct CDN Binary Link</span>
                              <div className="flex items-center gap-1.5">
                                <span className="text-slate-700 dark:text-slate-300 font-mono text-xs break-all">
                                  {apk.url || "N/A"}
                                </span>
                                {apk.url && (
                                  <button
                                    onClick={() => copyToClipboard(apk.url!, `cdn_${idx}`)}
                                    className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 shrink-0 p-1"
                                    title="Copy CDN link"
                                  >
                                    {copiedKey === `cdn_${idx}` ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                                  </button>
                                )}
                              </div>
                              <span className="text-[11px] text-slate-500 dark:text-slate-400 block">
                                Sideload Vector: <strong className="text-slate-700 dark:text-slate-300 font-mono">{apk.source || "homepage"}</strong>
                              </span>
                            </div>
                          </div>
                        </div>
                      </div>
                    )}

                    {/* 2. PERMISSIONS AUDIT */}
                    {subTab === "permissions" && (
                      <div className="space-y-4">
                        {/* Filter & Search Bar */}
                        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
                          <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl text-xs font-semibold">
                            {[
                              { id: "all", label: `All (${allPerms.length})` },
                              { id: "dangerous", label: `Dangerous (${dangerousPerms.length})` },
                              { id: "standard", label: `Standard (${allPerms.length - dangerousPerms.length})` }
                            ].map((f) => (
                              <button
                                key={f.id}
                                onClick={() => setPermFilter((prev) => ({ ...prev, [idx]: f.id }))}
                                className={`px-3 py-1 rounded-lg transition-colors ${
                                  pFilter === f.id
                                    ? "bg-white text-slate-900 shadow-xs dark:bg-slate-700 dark:text-white"
                                    : "text-slate-500 hover:text-slate-900 dark:hover:text-white"
                                }`}
                              >
                                {f.label}
                              </button>
                            ))}
                          </div>

                          <div className="relative w-full sm:w-64">
                            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
                            <input
                              type="text"
                              value={permSearch[idx] || ""}
                              onChange={(e) => setPermSearch((prev) => ({ ...prev, [idx]: e.target.value }))}
                              placeholder="Search permissions..."
                              className="w-full text-xs pl-8 pr-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 focus:outline-hidden focus:ring-1 focus:ring-emerald-500"
                            />
                          </div>
                        </div>

                        {/* Permissions Grid */}
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                          {filteredPerms.map((perm, pIdx) => {
                            const dangInfo = dangerousPerms.find((dp) => dp.permission === perm);
                            const isDang = !!dangInfo;
                            return (
                              <div
                                key={pIdx}
                                className={`p-3.5 rounded-xl border text-xs space-y-1.5 ${
                                  isDang
                                    ? dangInfo.severity === "CRITICAL"
                                      ? "bg-rose-50/40 dark:bg-rose-950/15 border-rose-200 dark:border-rose-900/50"
                                      : "bg-amber-50/40 dark:bg-amber-950/15 border-amber-200 dark:border-amber-900/50"
                                    : "bg-slate-50/60 dark:bg-slate-800/30 border-slate-200/60 dark:border-slate-700/60"
                                }`}
                              >
                                <div className="flex items-center justify-between">
                                  <span className="font-mono font-bold text-[11px] text-slate-900 dark:text-white break-all">
                                    {perm}
                                  </span>
                                  {isDang && (
                                    <span
                                      className={`text-[9px] font-bold px-1.5 py-0.5 rounded-full shrink-0 ml-2 ${
                                        dangInfo.severity === "CRITICAL"
                                          ? "bg-rose-100 dark:bg-rose-900 text-rose-700 dark:text-rose-300"
                                          : "bg-amber-100 dark:bg-amber-900 text-amber-700 dark:text-amber-300"
                                      }`}
                                    >
                                      {dangInfo.severity}
                                    </span>
                                  )}
                                </div>
                                {isDang ? (
                                  <p className="text-[11px] text-slate-600 dark:text-slate-400 leading-snug">
                                    <strong className="text-slate-800 dark:text-slate-200">{dangInfo.label}:</strong> {dangInfo.risk}
                                  </p>
                                ) : (
                                  <p className="text-[11px] text-slate-400">
                                    Standard platform permission.
                                  </p>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      </div>
                    )}

                    {/* 3. C2 & ENDPOINTS */}
                    {subTab === "endpoints" && (
                      <div className="space-y-4">
                        <div className="flex flex-col sm:flex-row items-center justify-between gap-3 pb-3 border-b border-slate-100 dark:border-slate-800">
                          <div>
                            <h5 className="font-bold text-slate-900 dark:text-white text-xs">
                              Extracted C2, WebSockets & Server Endpoints ({endpoints.length})
                            </h5>
                            <p className="text-[11px] text-slate-500">
                              Recovered by scanning all literal strings inside Dalvik Executables (DEX).
                            </p>
                          </div>
                          <div className="relative w-full sm:w-64">
                            <Search className="w-3.5 h-3.5 absolute left-3 top-2.5 text-slate-400" />
                            <input
                              type="text"
                              value={endpointSearch[idx] || ""}
                              onChange={(e) => setEndpointSearch((prev) => ({ ...prev, [idx]: e.target.value }))}
                              placeholder="Filter URLs or domains..."
                              className="w-full text-xs pl-8 pr-3 py-1.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200 focus:outline-hidden focus:ring-1 focus:ring-emerald-500"
                            />
                          </div>
                        </div>

                        {endpoints.length > 0 ? (
                          <div className="divide-y divide-slate-100 dark:divide-slate-800/60 max-h-96 overflow-y-auto rounded-xl border border-slate-200/60 dark:border-slate-700/60 bg-slate-50/40 dark:bg-slate-800/20 text-xs">
                            {endpoints.map((ep, eIdx) => {
                              const isHttp = ep.startsWith("http://");
                              return (
                                <div key={eIdx} className="p-3 flex items-center justify-between gap-3 hover:bg-slate-100/60 dark:hover:bg-slate-800/40">
                                  <div className="flex items-center gap-2 overflow-hidden">
                                    <span
                                      className={`text-[9px] font-bold px-1.5 py-0.5 rounded-md font-mono shrink-0 ${
                                        isHttp
                                          ? "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300"
                                          : "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                                      }`}
                                    >
                                      {isHttp ? "HTTP (INSECURE)" : "HTTPS"}
                                    </span>
                                    <span className="font-mono text-slate-800 dark:text-slate-200 truncate">
                                      {ep}
                                    </span>
                                  </div>
                                  <button
                                    onClick={() => copyToClipboard(ep, `ep_${idx}_${eIdx}`)}
                                    className="p-1 rounded-md hover:bg-slate-200 dark:hover:bg-slate-700 text-slate-400 hover:text-slate-600 shrink-0"
                                    title="Copy Endpoint"
                                  >
                                    {copiedKey === `ep_${idx}_${eIdx}` ? (
                                      <Check className="w-3.5 h-3.5 text-emerald-500" />
                                    ) : (
                                      <Copy className="w-3.5 h-3.5" />
                                    )}
                                  </button>
                                </div>
                              );
                            })}
                          </div>
                        ) : (
                          <div className="p-8 text-center text-xs text-slate-400 bg-slate-50 dark:bg-slate-800/40 rounded-xl">
                            No external C2 or API endpoints found matching query.
                          </div>
                        )}
                      </div>
                    )}

                    {/* 4. BANKING, SYNDICATES & SECRETS */}
                    {subTab === "financial" && (
                      <div className="space-y-6">
                        {/* Payment Gateways & UPI VPAs */}
                        <div className="space-y-3">
                          <h5 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
                            <CreditCard className="w-4 h-4 text-emerald-500" />
                            Payment Rails & Gateway SDKs
                          </h5>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                            <div className="p-4 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-2">
                              <span className="font-semibold text-slate-700 dark:text-slate-300">
                                Embedded Payment Gateways:
                              </span>
                              {analysis?.detected_payment_gateways && analysis.detected_payment_gateways.length > 0 ? (
                                <div className="flex flex-wrap gap-1.5">
                                  {analysis.detected_payment_gateways.map((gw, gIdx) => (
                                    <span
                                      key={gIdx}
                                      className="font-bold text-[11px] px-2.5 py-1 rounded-lg bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800"
                                    >
                                      {gw}
                                    </span>
                                  ))}
                                </div>
                              ) : (
                                <p className="text-slate-400 text-xs">No direct SDK symbols found (uses Webview checkout).</p>
                              )}
                            </div>

                            <div className="p-4 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-2">
                              <span className="font-semibold text-slate-700 dark:text-slate-300">
                                Discovered UPI Handles:
                              </span>
                              {analysis?.extracted_upis && analysis.extracted_upis.length > 0 ? (
                                <div className="space-y-1">
                                  {analysis.extracted_upis.map((u, uIdx) => (
                                    <div key={uIdx} className="font-mono text-emerald-600 dark:text-emerald-400 text-xs flex items-center justify-between">
                                      <span>{u}</span>
                                      <button onClick={() => copyToClipboard(u, `upi_${idx}_${uIdx}`)}>
                                        {copiedKey === `upi_${idx}_${uIdx}` ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3 text-slate-400" />}
                                      </button>
                                    </div>
                                  ))}
                                </div>
                              ) : (
                                <p className="text-slate-400 text-xs">No hardcoded UPI VPAs (dynamically loaded via API).</p>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* Telegram & WhatsApp Syndicates */}
                        <div className="space-y-3">
                          <h5 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
                            <Send className="w-4 h-4 text-blue-500" />
                            Telegram & WhatsApp Syndicate Handles
                          </h5>
                          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                            <div className="p-4 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-2">
                              <span className="font-semibold text-slate-700 dark:text-slate-300">Telegram Channels & Bots:</span>
                              {analysis?.extracted_telegrams && analysis.extracted_telegrams.length > 0 ? (
                                <div className="space-y-1">
                                  {analysis.extracted_telegrams.map((t, tIdx) => (
                                    <a
                                      key={tIdx}
                                      href={t.startsWith("http") ? t : `https://${t}`}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="font-mono text-blue-600 dark:text-blue-400 hover:underline block truncate"
                                    >
                                      {t}
                                    </a>
                                  ))}
                                </div>
                              ) : (
                                <p className="text-slate-400 text-xs">None embedded directly in bytecode.</p>
                              )}
                            </div>

                            <div className="p-4 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-2">
                              <span className="font-semibold text-slate-700 dark:text-slate-300">WhatsApp VIP & Support Links:</span>
                              {analysis?.extracted_whatsapps && analysis.extracted_whatsapps.length > 0 ? (
                                <div className="space-y-1">
                                  {analysis.extracted_whatsapps.map((w, wIdx) => (
                                    <a
                                      key={wIdx}
                                      href={w}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="font-mono text-emerald-600 dark:text-emerald-400 hover:underline block truncate"
                                    >
                                      {w}
                                    </a>
                                  ))}
                                </div>
                              ) : (
                                <p className="text-slate-400 text-xs">None embedded directly in bytecode.</p>
                              )}
                            </div>
                          </div>
                        </div>

                        {/* Hardcoded Cloud Secrets */}
                        {analysis?.hardcoded_secrets && analysis.hardcoded_secrets.length > 0 && (
                          <div className="space-y-3">
                            <h5 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
                              <Key className="w-4 h-4 text-amber-500" />
                              Hardcoded Cloud Credentials & API Keys ({analysis.hardcoded_secrets.length})
                            </h5>
                            <div className="space-y-2">
                              {analysis.hardcoded_secrets.map((sec, sIdx) => (
                                <div key={sIdx} className="p-3 bg-amber-50/60 dark:bg-amber-950/20 border border-amber-200 dark:border-amber-900/60 rounded-xl flex items-center justify-between text-xs">
                                  <div className="space-y-0.5">
                                    <span className="font-bold text-amber-900 dark:text-amber-300">{sec.type}</span>
                                    <div className="font-mono text-slate-700 dark:text-slate-300">{sec.value}</div>
                                  </div>
                                  {sec.cwe && (
                                    <span className="text-[10px] font-mono text-amber-800 dark:text-amber-400 bg-amber-100 dark:bg-amber-900/60 px-2 py-0.5 rounded-md">
                                      {sec.cwe}
                                    </span>
                                  )}
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {/* 5. SIGNING CERTIFICATE */}
                    {subTab === "certificate" && (
                      <div className="space-y-4">
                        {cert ? (
                          <div className="bg-slate-50/80 dark:bg-slate-800/40 rounded-2xl border border-slate-200 dark:border-slate-800 p-6 space-y-4 text-xs">
                            <div className="flex items-center justify-between">
                              <div className="flex items-center gap-2">
                                <Award className="w-5 h-5 text-emerald-500" />
                                <h5 className="font-bold text-slate-900 dark:text-white text-sm">
                                  X.509 Developer Signing Certificate Details
                                </h5>
                              </div>
                              <span
                                className={`text-[10px] font-bold px-2 py-0.5 rounded-full ${
                                  cert.is_debug
                                    ? "bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300"
                                    : "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                                }`}
                              >
                                {cert.is_debug ? "INSECURE DEBUG KEY" : "PRODUCTION SIGNATURE"}
                              </span>
                            </div>

                            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                              <div className="space-y-2 p-4 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800">
                                <span className="font-bold text-slate-700 dark:text-slate-300 block">
                                  Subject (Publisher Identity)
                                </span>
                                <div className="font-mono text-slate-600 dark:text-slate-400 space-y-1">
                                  {Object.entries(cert.subject).map(([k, v]) => (
                                    <div key={k}>
                                      <span className="text-slate-400">{k}:</span> <strong>{v}</strong>
                                    </div>
                                  ))}
                                </div>
                              </div>

                              <div className="space-y-2 p-4 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800">
                                <span className="font-bold text-slate-700 dark:text-slate-300 block">
                                  Issuer Authority
                                </span>
                                <div className="font-mono text-slate-600 dark:text-slate-400 space-y-1">
                                  {Object.entries(cert.issuer).map(([k, v]) => (
                                    <div key={k}>
                                      <span className="text-slate-400">{k}:</span> <strong>{v}</strong>
                                    </div>
                                  ))}
                                </div>
                              </div>
                            </div>

                            {/* Fingerprints & Validity */}
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
                              <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800">
                                <span className="text-[11px] text-slate-400 block">Serial Number</span>
                                <span className="font-mono font-bold text-slate-800 dark:text-slate-200 text-xs">
                                  {cert.serial_number}
                                </span>
                              </div>
                              <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800">
                                <span className="text-[11px] text-slate-400 block">Valid Range</span>
                                <span className="font-mono text-slate-800 dark:text-slate-200 text-xs">
                                  {cert.valid_from} to {cert.valid_to}
                                </span>
                              </div>
                              <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800">
                                <span className="text-[11px] text-slate-400 block">Scheme & Expiry</span>
                                <span className="font-bold text-slate-800 dark:text-slate-200 text-xs">
                                  Scheme {cert.signature_scheme?.toUpperCase()} · {cert.is_expired ? "⚠️ EXPIRED" : "✔ Valid"}
                                </span>
                              </div>
                            </div>

                            {/* SHA-256 Fingerprint */}
                            <div className="p-3 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/60 dark:border-slate-800 space-y-1">
                              <div className="flex items-center justify-between text-[11px] text-slate-400">
                                <span>Certificate SHA-256 Fingerprint</span>
                                <button
                                  onClick={() => copyToClipboard(cert.sha256_fingerprint, `cert_sha_${idx}`)}
                                  className="text-slate-400 hover:text-slate-600 flex items-center gap-1"
                                >
                                  {copiedKey === `cert_sha_${idx}` ? <Check className="w-3 h-3 text-emerald-500" /> : <Copy className="w-3 h-3" />}
                                </button>
                              </div>
                              <div className="font-mono text-[11px] text-slate-800 dark:text-slate-200 break-all select-all">
                                {cert.sha256_fingerprint}
                              </div>
                            </div>
                          </div>
                        ) : (
                          <div className="p-8 text-center text-xs text-slate-400 bg-slate-50 dark:bg-slate-800/40 rounded-xl">
                            Could not parse signing certificate for this binary.
                          </div>
                        )}
                      </div>
                    )}

                    {/* 6. RAW ANDROIDMANIFEST.XML */}
                    {subTab === "manifest" && (
                      <div className="space-y-3">
                        <div className="flex items-center justify-between">
                          <h5 className="font-bold text-slate-900 dark:text-white text-xs flex items-center gap-1.5">
                            <Code className="w-4 h-4 text-slate-500" />
                            Decoded AndroidManifest.xml
                          </h5>
                          {analysis?.raw_manifest_xml && (
                            <button
                              onClick={() => copyToClipboard(analysis.raw_manifest_xml!, `manifest_${idx}`)}
                              className="text-xs font-semibold px-3 py-1.5 rounded-lg bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 flex items-center gap-1.5 transition-colors"
                            >
                              {copiedKey === `manifest_${idx}` ? (
                                <>
                                  <Check className="w-3.5 h-3.5 text-emerald-500" /> Copied XML
                                </>
                              ) : (
                                <>
                                  <Copy className="w-3.5 h-3.5" /> Copy Manifest
                                </>
                              )}
                            </button>
                          )}
                        </div>

                        <div className="max-h-96 overflow-y-auto rounded-xl p-4 bg-slate-950 text-slate-300 font-mono text-[11px] leading-relaxed border border-slate-800">
                          <pre>{analysis?.raw_manifest_xml || "<!-- No manifest parsed -->"}</pre>
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      ) : (
        /* Empty State */
        <div className="p-16 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8 space-y-3">
          <Smartphone className="w-12 h-12 text-slate-300 dark:text-slate-600 mx-auto" />
          <h3 className="text-base font-semibold text-slate-900 dark:text-white">
            No Mobile APKs Harvested
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto leading-relaxed">
            The automated crawler inspected homepage download widgets, popups, and dialogs on{" "}
            <strong>{data.domain}</strong> but did not detect direct <code className="font-mono text-emerald-600 dark:text-emerald-400">.apk</code> downloads during this session.
          </p>
        </div>
      )}
    </div>
  );
}
