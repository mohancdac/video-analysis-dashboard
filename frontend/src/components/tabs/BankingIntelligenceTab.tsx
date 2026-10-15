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
  Banknote
} from "lucide-react";

interface BankingIntelData {
  status: string;
  task_id: number;
  domain: string;
  vpas: string[];
  bank_details_detected: boolean;
  qr_detected: boolean;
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
          Synthesizing cashier telemetry, mule accounts & payment endpoints...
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
              Mule Bank Account
            </span>
            <Landmark className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-3">
            <span
              className={`text-base font-bold px-2.5 py-0.5 rounded-full inline-block ${
                data.bank_details_detected
                  ? "bg-rose-100 text-rose-700 dark:bg-rose-950/40 dark:text-rose-300"
                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
              }`}
            >
              {data.bank_details_detected ? "🚨 Account Detected" : "Not Intercepted"}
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
          <div className="mt-3">
            <span
              className={`text-base font-bold px-2.5 py-0.5 rounded-full inline-block ${
                data.qr_detected
                  ? "bg-amber-100 text-amber-700 dark:bg-amber-950/40 dark:text-amber-300"
                  : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
              }`}
            >
              {data.qr_detected ? "📱 Dynamic QR Triggered" : "None Detected"}
            </span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {data.qr_detected ? "Checkout generated payee QR" : "No QR popups encountered"}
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

      {/* Main Content Sections */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Left: Captured Payee VPAs & Aggregators */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-6 shadow-xs space-y-5">
          <div className="flex items-center gap-2 border-b border-slate-100 dark:border-slate-800 pb-3">
            <CreditCard className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
            <h3 className="font-bold text-slate-900 dark:text-white text-sm">
              Captured UPI Virtual Payment Addresses (VPAs)
            </h3>
          </div>

          {data.vpas.length > 0 ? (
            <div className="space-y-2">
              {data.vpas.map((vpa, idx) => (
                <div
                  key={idx}
                  className="flex items-center justify-between bg-emerald-50/50 dark:bg-emerald-950/30 border border-emerald-100 dark:border-emerald-900/40 px-3.5 py-2 rounded-xl text-xs font-mono"
                >
                  <span className="font-bold text-emerald-900 dark:text-emerald-200 select-all">{vpa}</span>
                  <button
                    onClick={() => copyToClipboard(vpa, `vpa_${idx}`)}
                    className="text-slate-400 hover:text-slate-600 cursor-pointer ml-2"
                  >
                    {copiedKey === `vpa_${idx}` ? (
                      <span className="text-emerald-500 text-[10px] font-bold">Copied!</span>
                    ) : (
                      <Copy className="w-3.5 h-3.5" />
                    )}
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <div className="p-6 text-center text-slate-400 text-xs italic">
              No plain-text UPI handles detected in static DOM. Review API telemetry or QR code frames for dynamically rendered handles.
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
                {data.crypto_wallets.map((cw, i) => (
                  <div key={i} className="p-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 border border-slate-200/60 dark:border-slate-700/60 text-xs space-y-1">
                    <div className="flex justify-between font-bold text-slate-800 dark:text-slate-200">
                      <span>{cw.network || "USDT / TRC-20"}</span>
                      <span className="text-amber-600 dark:text-amber-400">{cw.token || "USDT"}</span>
                    </div>
                    <div className="font-mono text-[11px] text-slate-600 dark:text-slate-300 break-all select-all">
                      {cw.address || cw.wallet_address}
                    </div>
                  </div>
                ))}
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
    </div>
  );
}
