import { useState, useEffect } from "react";
import axios from "axios";
import {
  CreditCard,
  Building,
  QrCode,
  Coins,
  ShieldAlert,
  Copy,
  Check,
  ExternalLink,
  Loader2,
  AlertCircle,
  ArrowUpRight,
  Landmark,
  Layers,
  Banknote,
  Eye,
  X,
  Sparkles,
  ShieldCheck,
  Search
} from "lucide-react";

interface QrCodeItem {
  filename: string;
  captures?: string[];
  image_url: string;
  raw_payload?: string | null;
  is_decoded: boolean;
  category: string;
  purpose: string;
  brief: string;
  upi_id?: string | null;
  merchant_name?: string | null;
  amount?: string | null;
  currency?: string | null;
  crypto_address?: string | null;
  crypto_network?: string | null;
  timestamps?: string[];
}

interface BankingIntelData {
  status: string;
  task_id: number;
  domain: string;
  vpas: string[];
  bank_details_detected: boolean;
  qr_detected: boolean;
  total_qr_codes?: number;
  qr_codes?: QrCodeItem[];
  deposit_channels: any[];
  crypto_wallets: any[];
  transaction_events: any[];
  recharge_slabs: number[];
  payment_aggregators: string[];
}

export function BankingIntelligenceTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<BankingIntelData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [previewQr, setPreviewQr] = useState<QrCodeItem | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchBanking = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<BankingIntelData>(`/api/tasks/${taskId}/banking-intel`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load banking intelligence");
          setLoading(false);
        }
      }
    };

    fetchBanking();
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
        <Loader2 className="w-8 h-8 animate-spin text-amber-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Synthesizing cashier data, payment accounts & payment QR code matrices...
        </p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">Banking Intelligence Unavailable</h3>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          {error || "No banking telemetry recorded for this task."}
        </p>
      </div>
    );
  }

  const qrList = data.qr_codes || [];
  const qrVpaSet = new Set(qrList.map((q) => q.upi_id).filter(Boolean));

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Metric Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Extracted VPAs */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Captured Payee VPAs
            </span>
            <CreditCard className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {data.vpas.length}
            </span>
            <span className="text-xs text-slate-400 font-medium">addresses</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.vpas.length > 0 ? "UPI payment handles intercepted" : "No direct VPA exposed"}
          </p>
        </div>

        {/* Bank Details Status */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Beneficiary Bank Account
            </span>
            <Landmark className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-3">
            <span
              className={`text-base font-bold px-2.5 py-0.5 rounded-full inline-flex items-center gap-1.5 ${
                data.bank_details_detected
                  ? "bg-rose-100 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300"
                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
              }`}
            >
              {data.bank_details_detected ? (
                <>
                  <ShieldAlert className="w-4 h-4 text-rose-600 dark:text-rose-400" />
                  <span>Account Detected</span>
                </>
              ) : (
                "Not Intercepted"
              )}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.bank_details_detected ? "Direct bank transfer channel" : "Gateway tokenization active"}
          </p>
        </div>

        {/* Dynamic QR Evidence */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Payment QR Codes
            </span>
            <QrCode className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {qrList.length > 0 ? qrList.length : data.qr_detected ? 1 : 0}
            </span>
            <span className="text-xs text-slate-400 font-medium">captured</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {qrList.length > 0
              ? `${qrList.filter((q) => q.is_decoded).length} decoded via PyZbar`
              : data.qr_detected
              ? "Dynamic QR code detected in session"
              : "No QR popups encountered"}
          </p>
        </div>

        {/* Aggregators */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Gateway Aggregators
            </span>
            <Layers className="w-4 h-4 text-purple-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {data.payment_aggregators.length}
            </span>
            <span className="text-xs text-slate-400 font-medium">hosts</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Third-party cashier routing
          </p>
        </div>
      </div>

      {/* Primary Section: Captured Payment QR Code Evidence & Payee Intel */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 dark:border-slate-800 pb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-xl bg-indigo-50 dark:bg-indigo-950/50 flex items-center justify-center text-indigo-600 dark:text-indigo-400">
              <QrCode className="w-4 h-4" />
            </div>
            <div>
              <h3 className="font-bold text-slate-900 dark:text-white text-sm">
                Captured Payment QR Code Evidence & Decoded Payee Matrix
              </h3>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Visual matrix scan decoded using PyZbar and computer vision algorithms
              </p>
            </div>
          </div>
          {qrList.length > 0 && (
            <span className="text-xs font-bold font-mono px-2.5 py-1 rounded-lg bg-indigo-50 text-indigo-700 dark:bg-indigo-950/40 dark:text-indigo-300 border border-indigo-200 dark:border-indigo-800">
              {qrList.length} Unique QR {qrList.length === 1 ? "Evidence" : "Evidences"}
            </span>
          )}
        </div>

        {qrList.length > 0 ? (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {qrList.map((qr, idx) => {
              const isUpi = qr.category === "UPI_PAYMENT" || Boolean(qr.upi_id);
              const isCrypto = qr.category === "CRYPTO_WALLET" || Boolean(qr.crypto_address);
              const isApk = qr.category === "APP_DISTRIBUTION";

              return (
                <div
                  key={idx}
                  className="bg-slate-50/70 dark:bg-slate-800/40 border border-slate-200/80 dark:border-slate-700/80 rounded-2xl p-4 flex flex-col justify-between space-y-4 hover:border-indigo-300 dark:hover:border-indigo-700 transition-colors"
                >
                  <div className="space-y-3.5">
                    {/* Header Row: Type and Captures */}
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {isUpi && (
                          <span className="px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-emerald-100 text-emerald-800 dark:bg-emerald-950/50 dark:text-emerald-300 border border-emerald-300 dark:border-emerald-800 flex items-center gap-1">
                            <CreditCard className="w-3 h-3" /> UPI Payment QR
                          </span>
                        )}
                        {isCrypto && (
                          <span className="px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-purple-100 text-purple-800 dark:bg-purple-950/50 dark:text-purple-300 border border-purple-300 dark:border-purple-800 flex items-center gap-1">
                            <Coins className="w-3 h-3" /> {qr.crypto_network || "Crypto Wallet"}
                          </span>
                        )}
                        {isApk && (
                          <span className="px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-blue-100 text-blue-800 dark:bg-blue-950/50 dark:text-blue-300 border border-blue-300 dark:border-blue-800">
                            APK Download Link
                          </span>
                        )}
                        {!isUpi && !isCrypto && !isApk && (
                          <span className="px-2.5 py-0.5 rounded-md text-[11px] font-bold bg-slate-200 text-slate-800 dark:bg-slate-700 dark:text-slate-200">
                            {qr.category || "QR Code"}
                          </span>
                        )}
                        <span className="text-[10px] text-slate-500 font-mono">
                          {qr.captures && qr.captures.length > 1
                            ? `${qr.captures.length} frames captured`
                            : qr.filename}
                        </span>
                      </div>

                      {qr.is_decoded ? (
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-50 text-emerald-700 dark:bg-emerald-950/40 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 flex items-center gap-1 shrink-0">
                          <Check className="w-2.5 h-2.5" /> PyZbar Decoded
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-amber-50 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
                          Visual Only
                        </span>
                      )}
                    </div>

                    {/* Image and Primary Information Flex */}
                    <div className="flex items-start gap-3.5">
                      {/* QR Thumbnail */}
                      <div
                        onClick={() => setPreviewQr(qr)}
                        className="relative group w-28 h-28 shrink-0 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-xl p-1.5 flex items-center justify-center cursor-pointer shadow-2xs overflow-hidden"
                        title="Click to zoom QR Code"
                      >
                        <img
                          src={qr.image_url}
                          alt="Captured QR Evidence"
                          className="w-full h-full object-contain group-hover:scale-105 transition-transform"
                        />
                        <div className="absolute inset-0 bg-slate-950/40 opacity-0 group-hover:opacity-100 transition-opacity flex items-center justify-center text-white text-[10px] font-bold gap-1">
                          <Eye className="w-3.5 h-3.5" /> Zoom
                        </div>
                      </div>

                      {/* Decoded Entities */}
                      <div className="space-y-2 flex-1 min-w-0">
                        {/* Extracted UPI ID */}
                        {qr.upi_id && (
                          <div className="p-2.5 bg-emerald-50/70 dark:bg-emerald-950/30 border border-emerald-200 dark:border-emerald-800/80 rounded-xl space-y-1">
                            <span className="text-[10px] uppercase font-bold text-emerald-800 dark:text-emerald-400 tracking-wider block">
                              Payee UPI ID (VPA)
                            </span>
                            <div className="flex items-center justify-between gap-1.5">
                              <span className="font-mono font-bold text-xs text-emerald-950 dark:text-emerald-100 select-all truncate">
                                {qr.upi_id}
                              </span>
                              <button
                                onClick={() => copyToClipboard(qr.upi_id!, `vpa_qr_${idx}`)}
                                className="px-2 py-0.5 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[10px] font-bold flex items-center gap-1 cursor-pointer shrink-0 transition-colors"
                              >
                                {copiedKey === `vpa_qr_${idx}` ? (
                                  <>
                                    <Check className="w-2.5 h-2.5" /> Copied
                                  </>
                                ) : (
                                  <>
                                    <Copy className="w-2.5 h-2.5" /> Copy
                                  </>
                                )}
                              </button>
                            </div>
                            {qr.merchant_name && (
                              <div className="text-[11px] text-emerald-800 dark:text-emerald-300 font-medium pt-0.5">
                                Payee: <strong>{qr.merchant_name}</strong>
                              </div>
                            )}
                          </div>
                        )}

                        {/* Extracted Crypto Address */}
                        {qr.crypto_address && (
                          <div className="p-2.5 bg-purple-50/70 dark:bg-purple-950/30 border border-purple-200 dark:border-purple-800/80 rounded-xl space-y-1">
                            <span className="text-[10px] uppercase font-bold text-purple-800 dark:text-purple-400 tracking-wider block">
                              Deposit Crypto Wallet ({qr.crypto_network || "TRC-20"})
                            </span>
                            <div className="flex items-center justify-between gap-1.5">
                              <span className="font-mono font-bold text-[11px] text-purple-950 dark:text-purple-100 select-all truncate">
                                {qr.crypto_address}
                              </span>
                              <button
                                onClick={() => copyToClipboard(qr.crypto_address!, `crypto_qr_${idx}`)}
                                className="px-2 py-0.5 rounded bg-purple-600 hover:bg-purple-700 text-white text-[10px] font-bold flex items-center gap-1 cursor-pointer shrink-0 transition-colors"
                              >
                                {copiedKey === `crypto_qr_${idx}` ? (
                                  <>
                                    <Check className="w-2.5 h-2.5" /> Copied
                                  </>
                                ) : (
                                  <>
                                    <Copy className="w-2.5 h-2.5" /> Copy
                                  </>
                                )}
                              </button>
                            </div>
                          </div>
                        )}

                        {/* Amount or URL */}
                        {qr.amount && (
                          <div className="text-xs text-slate-700 dark:text-slate-300 font-medium">
                            Preset Amount: <span className="font-bold text-slate-900 dark:text-white">₹{qr.amount}</span>
                          </div>
                        )}

                        {qr.purpose && !qr.upi_id && !qr.crypto_address && (
                          <div className="text-xs font-semibold text-slate-800 dark:text-slate-200">
                            {qr.purpose}
                          </div>
                        )}

                        {qr.timestamps && qr.timestamps.length > 0 && (
                          <div className="text-[10px] text-slate-500 font-mono">
                            Timeline Segment: {qr.timestamps.join(", ")}
                          </div>
                        )}
                      </div>
                    </div>

                    {/* Raw Decoded Matrix Payload */}
                    {qr.raw_payload && (
                      <div className="bg-slate-100 dark:bg-slate-900/80 rounded-xl p-2.5 border border-slate-200 dark:border-slate-700 text-[11px] font-mono space-y-1">
                        <div className="flex items-center justify-between text-slate-400 text-[10px] font-semibold">
                          <span>Raw Matrix Decoded Payload:</span>
                          <button
                            onClick={() => copyToClipboard(qr.raw_payload!, `raw_qr_${idx}`)}
                            className="hover:text-slate-600 dark:hover:text-slate-200 flex items-center gap-1 cursor-pointer"
                          >
                            {copiedKey === `raw_qr_${idx}` ? (
                              <span className="text-emerald-500 font-bold">Copied Payload</span>
                            ) : (
                              <>
                                <Copy className="w-3 h-3" /> Copy String
                              </>
                            )}
                          </button>
                        </div>
                        <div className="break-all select-all text-slate-800 dark:text-slate-200 leading-tight">
                          {qr.raw_payload}
                        </div>
                      </div>
                    )}

                    {/* Explanatory Brief for Law Enforcement */}
                    {qr.brief && (
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 leading-relaxed italic">
                        {qr.brief}
                      </p>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="p-8 text-center bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-dashed border-slate-200 dark:border-slate-700 space-y-2">
            <QrCode className="w-8 h-8 text-slate-300 dark:text-slate-600 mx-auto" />
            <div className="text-xs font-semibold text-slate-600 dark:text-slate-300">
              {data.qr_detected
                ? "Payment QR Code trigger detected in cashier stream (Visual matrix in frame recordings)."
                : "No payment QR codes detected in this investigation session."}
            </div>
            <p className="text-[11px] text-slate-400 max-w-md mx-auto">
              Dynamic UPI or crypto QR codes presented on checkout will automatically be decoded via PyZbar and rendered here with their payee handles and deposit addresses.
            </p>
          </div>
        )}
      </div>

      {/* Main Content Sections */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Captured Payee VPAs & Aggregators */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
          <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
            <div className="flex items-center gap-2">
              <CreditCard className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
              <h3 className="font-bold text-slate-900 dark:text-white text-sm">
                Captured UPI Virtual Payment Addresses (VPAs) ({data.vpas.length})
              </h3>
            </div>
            {data.vpas.length > 0 && (
              <span className="text-[10px] font-bold text-emerald-600 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/50 px-2 py-0.5 rounded-full border border-emerald-200 dark:border-emerald-800">
                Actionable Evidence
              </span>
            )}
          </div>

          {data.vpas.length > 0 ? (
            <div className="space-y-2">
              {data.vpas.map((vpa, idx) => {
                const isFromQr = qrVpaSet.has(vpa);
                return (
                  <div
                    key={idx}
                    className="flex items-center justify-between bg-emerald-50/50 dark:bg-emerald-950/30 border border-emerald-100 dark:border-emerald-900/40 px-3.5 py-2.5 rounded-xl text-xs font-mono"
                  >
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-bold text-emerald-900 dark:text-emerald-200 select-all truncate">
                        {vpa}
                      </span>
                      {isFromQr && (
                        <span className="px-1.5 py-0.5 rounded bg-indigo-100 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300 text-[9px] font-bold font-sans flex items-center gap-0.5 shrink-0">
                          <QrCode className="w-2.5 h-2.5" /> QR Decoded
                        </span>
                      )}
                    </div>
                    <button
                      onClick={() => copyToClipboard(vpa, `vpa_${idx}`)}
                      className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer ml-2 shrink-0"
                      title="Copy UPI VPA"
                    >
                      {copiedKey === `vpa_${idx}` ? (
                        <span className="text-emerald-500 text-[10px] font-bold">Copied!</span>
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                  </div>
                );
              })}
            </div>
          ) : (
            <div className="p-6 text-center text-slate-400 text-xs italic space-y-1">
              <div>No plain-text UPI handles detected in static DOM or QR codes.</div>
              {data.crypto_wallets.length > 0 && (
                <div className="text-[11px] text-purple-600 dark:text-purple-400 font-medium font-sans">
                  Note: This merchant utilizes cryptocurrency deposit addresses (USDT TRC-20) instead of direct domestic UPI.
                </div>
              )}
            </div>
          )}

          {/* Payment Aggregator Hosts */}
          {data.payment_aggregators.length > 0 && (
            <div className="pt-3 border-t border-slate-100 dark:border-slate-800 space-y-2">
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
                Identified Cashier Aggregators & Hosts:
              </span>
              <div className="flex flex-wrap gap-1.5">
                {data.payment_aggregators.map((host, idx) => (
                  <span
                    key={idx}
                    className="text-xs font-mono font-medium px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-800 dark:text-slate-200 border border-slate-200 dark:border-slate-700"
                  >
                    {host}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right: Recharge Slabs & Crypto Attributions */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
          <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
            <Coins className="w-5 h-5 text-amber-500" />
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">
              Crypto Wallets & Recharge Slabs
            </h3>
          </div>

          {/* Recharge Slabs */}
          {data.recharge_slabs.length > 0 && (
            <div className="space-y-2">
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
                Detected Deposit Recharge Slabs (INR):
              </span>
              <div className="flex flex-wrap gap-2">
                {data.recharge_slabs.map((slab, i) => (
                  <span
                    key={i}
                    className="text-xs font-bold px-3 py-1 rounded-lg bg-amber-50 text-amber-800 dark:bg-amber-950/40 dark:text-amber-300 border border-amber-200 dark:border-amber-800"
                  >
                    ₹{slab.toLocaleString()}
                  </span>
                ))}
              </div>
            </div>
          )}

          {/* Crypto Wallets */}
          {data.crypto_wallets.length > 0 ? (
            <div className="space-y-2 pt-2">
              <span className="text-xs font-semibold text-slate-700 dark:text-slate-300 block">
                Cryptocurrency Wallets & Addresses:
              </span>
              <div className="space-y-2">
                {data.crypto_wallets.map((cw, i) => {
                  const addr = cw.address || cw.wallet_address;
                  if (!addr) return null;
                  return (
                    <div
                      key={i}
                      className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/60 dark:border-slate-700/60 text-xs space-y-1.5"
                    >
                      <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                        <span className="flex items-center gap-1.5">
                          <Coins className="w-3.5 h-3.5 text-purple-500" />
                          {cw.network || cw.currency || "USDT / TRC-20"}
                        </span>
                        {cw.source && (
                          <span className="text-[10px] font-normal text-slate-400 font-mono">
                            {cw.source}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <div className="font-mono text-[11px] text-slate-600 dark:text-slate-300 break-all select-all">
                          {addr}
                        </div>
                        <button
                          onClick={() => copyToClipboard(addr, `crypto_${i}`)}
                          className="text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 cursor-pointer shrink-0"
                          title="Copy Wallet Address"
                        >
                          {copiedKey === `crypto_${i}` ? (
                            <span className="text-purple-500 text-[10px] font-bold">Copied!</span>
                          ) : (
                            <Copy className="w-3.5 h-3.5" />
                          )}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="p-6 text-center text-slate-400 text-xs italic">
              No cryptocurrency deposit addresses (USDT TRC-20, BTC) detected during this session.
            </div>
          )}
        </div>
      </div>

      {/* Transaction Attribution History */}
      {data.transaction_events.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-4">
          <h3 className="font-bold text-slate-900 dark:text-white text-sm">
            Cashier Journey & Attributed Transaction Events ({data.transaction_events.length})
          </h3>
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-slate-200 dark:border-slate-800 text-slate-500 font-semibold">
                  <th className="py-2 px-3">Segment</th>
                  <th className="py-2 px-3">Timestamp</th>
                  <th className="py-2 px-3">Gateway / Channel</th>
                  <th className="py-2 px-3">Amount</th>
                  <th className="py-2 px-3">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                {data.transaction_events.map((evt, idx) => (
                  <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <td className="py-2.5 px-3 font-semibold text-slate-800 dark:text-slate-200">
                      #{evt.segment_index || idx + 1}
                    </td>
                    <td className="py-2.5 px-3 font-mono text-slate-500">
                      {evt.transaction_time || `${evt.start_time || 0}s`}
                    </td>
                    <td className="py-2.5 px-3 text-slate-800 dark:text-slate-200 font-medium">
                      {evt.payment_method || evt.gateway || "UPI / NetBanking"}
                    </td>
                    <td className="py-2.5 px-3 font-bold text-slate-900 dark:text-white">
                      {evt.amount ? `₹${evt.amount}` : "Dynamic"}
                    </td>
                    <td className="py-2.5 px-3">
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-300">
                        {evt.status || "Intercepted"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* QR Code Zoom Preview Modal */}
      {previewQr && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/80 backdrop-blur-xs">
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-3xl max-w-lg w-full p-6 shadow-2xl space-y-4 animate-in fade-in zoom-in-95 duration-150">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <QrCode className="w-5 h-5 text-indigo-600 dark:text-indigo-400" />
                <h4 className="font-bold text-sm text-slate-900 dark:text-white">
                  Payment QR Code Preview
                </h4>
              </div>
              <button
                onClick={() => setPreviewQr(null)}
                className="p-1 rounded-lg hover:bg-slate-100 dark:hover:bg-slate-800 text-slate-400 hover:text-slate-700 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="bg-slate-100 dark:bg-slate-950 p-4 rounded-2xl flex items-center justify-center">
              <img
                src={previewQr.image_url}
                alt="Enlarged QR Code"
                className="max-h-72 w-auto object-contain rounded-lg shadow-sm"
              />
            </div>

            {previewQr.upi_id && (
              <div className="p-3 bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 rounded-xl space-y-1">
                <span className="text-[10px] font-bold text-emerald-800 dark:text-emerald-300 uppercase tracking-wider">
                  Payee UPI Address (VPA)
                </span>
                <div className="font-mono font-bold text-sm text-emerald-950 dark:text-emerald-100 select-all">
                  {previewQr.upi_id}
                </div>
              </div>
            )}

            {previewQr.crypto_address && (
              <div className="p-3 bg-purple-50 dark:bg-purple-950/40 border border-purple-200 dark:border-purple-800 rounded-xl space-y-1">
                <span className="text-[10px] font-bold text-purple-800 dark:text-purple-300 uppercase tracking-wider">
                  Cryptocurrency Deposit Wallet ({previewQr.crypto_network || "USDT TRC-20"})
                </span>
                <div className="font-mono font-bold text-xs text-purple-950 dark:text-purple-100 select-all break-all">
                  {previewQr.crypto_address}
                </div>
              </div>
            )}

            {previewQr.raw_payload && (
              <div className="p-3 bg-slate-100 dark:bg-slate-800/80 rounded-xl text-xs font-mono break-all select-all text-slate-800 dark:text-slate-200">
                <strong>Payload:</strong> {previewQr.raw_payload}
              </div>
            )}

            <div className="flex justify-end pt-2">
              <button
                onClick={() => setPreviewQr(null)}
                className="px-4 py-2 rounded-xl bg-slate-900 text-white dark:bg-white dark:text-slate-900 font-bold text-xs cursor-pointer"
              >
                Close Preview
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
