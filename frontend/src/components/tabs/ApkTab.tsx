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
  HardDrive
} from "lucide-react";

interface ApkItem {
  filename: string;
  url: string;
  source: string;
  sha256?: string;
  md5?: string;
  size_mb?: number;
  size_bytes?: number;
  local_path?: string;
  file_available?: boolean;
  download_route?: string;
  timestamp?: string;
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

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-emerald-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Analyzing captured APK downloads and cryptographic hashes...
        </p>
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

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Metrics */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total APKs */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Discovered APKs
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

        {/* Total Storage Payload */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Total Package Size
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

        {/* Cryptographic SHA-256 */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Integrity Hashes
            </span>
            <Hash className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {apks.filter((a) => a.sha256).length}
            </span>
            <span className="text-xs text-slate-400 font-medium">SHA-256 calculated</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Court-admissible file checksums
          </p>
        </div>

        {/* Distribution Vector */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Distribution Method
            </span>
            <Cloud className="w-4 h-4 text-amber-500" />
          </div>
          <div className="mt-3">
            <span className="text-base font-bold text-slate-900 dark:text-white">
              {apks.length > 0 ? "Direct CDN Sideload" : "None Detected"}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Unregulated third-party host
          </p>
        </div>
      </div>

      {/* APK Evidence List */}
      {apks.length > 0 ? (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">
              Captured Android Package Files & Evidence Cards
            </h3>
            <span className="text-xs text-slate-500">
              Target Host: <strong className="text-slate-800 dark:text-slate-200">{data.domain}</strong>
            </span>
          </div>

          <div className="grid grid-cols-1 gap-4">
            {apks.map((apk, idx) => (
              <div
                key={idx}
                className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <div className="w-10 h-10 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 flex items-center justify-center shrink-0">
                      <Smartphone className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
                    </div>
                    <div>
                      <h4 className="font-bold text-slate-900 dark:text-white text-sm font-mono flex items-center gap-2">
                        {apk.filename}
                        <span className="text-[10px] font-sans font-bold px-2 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
                          {apk.source || "Discovered Sideload"}
                        </span>
                      </h4>
                      <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                        Captured at: {apk.timestamp || "Active crawl session"}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-2">
                    {apk.download_route && (
                      <a
                        href={apk.download_route}
                        download={apk.filename}
                        className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
                      >
                        <Download className="w-3.5 h-3.5" />
                        Download Binary ({apk.size_mb ? `${apk.size_mb} MB` : "APK"})
                      </a>
                    )}
                    {apk.url && (
                      <a
                        href={apk.url}
                        target="_blank"
                        rel="noreferrer"
                        className="bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 text-xs px-3 py-1.5 rounded-lg flex items-center gap-1 font-medium transition-colors"
                      >
                        Source Link <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                </div>

                {/* Hashes & Metadata */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 text-xs">
                  {/* SHA-256 */}
                  <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-1">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500">
                      <span>SHA-256 Checksum</span>
                      {apk.sha256 && (
                        <button
                          onClick={() => copyToClipboard(apk.sha256!, `sha_${idx}`)}
                          className="text-slate-400 hover:text-slate-600 flex items-center gap-1 cursor-pointer"
                        >
                          {copiedKey === `sha_${idx}` ? (
                            <span className="text-emerald-500 text-[10px] font-bold">Copied!</span>
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-slate-800 dark:text-slate-200 break-all select-all">
                      {apk.sha256 || "Pending extraction"}
                    </div>
                  </div>

                  {/* MD5 */}
                  <div className="p-3 bg-slate-50 dark:bg-slate-800/60 rounded-xl border border-slate-200/60 dark:border-slate-700/60 space-y-1">
                    <div className="flex items-center justify-between text-[11px] font-semibold text-slate-500">
                      <span>MD5 Hash & File Size</span>
                      {apk.md5 && (
                        <button
                          onClick={() => copyToClipboard(apk.md5!, `md5_${idx}`)}
                          className="text-slate-400 hover:text-slate-600 flex items-center gap-1 cursor-pointer"
                        >
                          {copiedKey === `md5_${idx}` ? (
                            <span className="text-emerald-500 text-[10px] font-bold">Copied!</span>
                          ) : (
                            <Copy className="w-3 h-3" />
                          )}
                        </button>
                      )}
                    </div>
                    <div className="font-mono text-[11px] text-slate-800 dark:text-slate-200 break-all select-all flex justify-between">
                      <span>{apk.md5 || "None"}</span>
                      {apk.size_bytes && (
                        <span className="text-slate-500 font-sans text-[11px]">
                          {(apk.size_bytes / (1024 * 1024)).toFixed(2)} MB ({apk.size_bytes.toLocaleString()} bytes)
                        </span>
                      )}
                    </div>
                  </div>
                </div>

                {/* Remote URL Origin */}
                <div className="text-xs bg-slate-50 dark:bg-slate-800/40 p-2.5 rounded-lg border border-slate-200/50 dark:border-slate-700/50 flex items-center justify-between">
                  <span className="text-slate-500 text-[11px] font-medium">Remote Origin URL:</span>
                  <span className="font-mono text-[11px] text-blue-600 dark:text-blue-400 truncate max-w-lg">
                    {apk.url}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div className="p-12 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto space-y-3">
          <Smartphone className="w-12 h-12 text-slate-300 dark:text-slate-600 mx-auto" />
          <h3 className="text-base font-bold text-slate-900 dark:text-white">
            No Mobile APKs Harvested
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto leading-relaxed">
            The crawler inspected homepage download widgets, popups, and dialogs on <strong>{data.domain}</strong> but did not detect direct `.apk` downloads during this session.
          </p>
        </div>
      )}
    </div>
  );
}
