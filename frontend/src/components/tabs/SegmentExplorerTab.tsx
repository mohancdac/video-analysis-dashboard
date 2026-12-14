import { useState, useEffect } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { cn, formatDurationMinSec, formatTimePoint, formatTimeWindowMinSec } from "@/lib/utils";
import {
  ArrowLeft,
  ArrowRight,
  Download,
  AlertTriangle,
  FileText,
  ChevronDown,
  ChevronUp,
  Sparkles,
  Target,
  CreditCard,
  Clock,
  ShieldAlert
} from "lucide-react";
import { OmniParserInspectorPanel } from "./OmniParserInspectorPanel";

// Categorization Logic Ported from Python
const CATEGORIZED_KEYWORDS: Record<string, string[]> = {
  "Financial / Banking": ["deposit", "withdraw", "withdrawal", "wallet", "cashier", "payment", "pay", "transactions", "transaction", "recharge", "upi", "bank"],
  "Incentives / Promos": ["bonus", "referral", "rewards", "reward"],
  "Authentication / PII": ["kyc", "profile", "account", "login", "log in", "sign in", "signin", "register", "sign up", "signup", "phone number", "phone", "mobile", "mobile number", "email", "e-mail"],
  "Gaming / Betting": ["bet", "casino", "spin", "play", "win", "jackpot", "odds", "dealer", "aviator", "slots", "cricket", "betfair"],
  "Crypto": ["usdt", "btc", "eth", "crypto", "bitcoin", "ethereum", "wallet address", "tron"],
};

function getSegmentCategories(seg: any): Record<string, string[]> {
  if (!seg) return {};
  const result: Record<string, string[]> = {};

  // 1. First, check pre-computed categorized_hits from backend
  if (seg.categorized_hits && typeof seg.categorized_hits === "object") {
    for (const [cat, words] of Object.entries(seg.categorized_hits)) {
      if (Array.isArray(words) && words.length > 0) {
        result[cat] = Array.from(new Set(words));
      }
    }
  }

  // 2. Incorporate banking_hits if not already included
  if (Array.isArray(seg.banking_hits) && seg.banking_hits.length > 0) {
    const existing = new Set(result["Financial"] || result["Financial / Banking"] || []);
    for (const w of seg.banking_hits) existing.add(w);
    result["Financial"] = Array.from(existing);
  }

  // 3. Incorporate crypto_hits if not already included
  if (Array.isArray(seg.crypto_hits) && seg.crypto_hits.length > 0) {
    const existing = new Set(result["Crypto"] || []);
    for (const w of seg.crypto_hits) existing.add(w);
    result["Crypto"] = Array.from(existing);
  }

  // 4. If still empty, scan ocr_text or ai_summary
  if (Object.keys(result).length === 0) {
    const text = ((seg.ocr_text || "") + " " + (seg.ai_summary || "")).toLowerCase();
    for (const [category, keywords] of Object.entries(CATEGORIZED_KEYWORDS)) {
      for (const kw of keywords) {
        if (text.includes(kw.toLowerCase())) {
          if (!result[category]) result[category] = [];
          if (!result[category].includes(kw)) result[category].push(kw);
        }
      }
    }
  }

  return result;
}

const CATEGORY_STYLES: Record<string, { badge: string; icon: string; title: string }> = {
  "Financial": {
    badge: "border-cyan-200 dark:border-cyan-800 bg-cyan-50 dark:bg-cyan-950/40 text-cyan-800 dark:text-cyan-300",
    icon: "🏦",
    title: "Financial / Banking"
  },
  "Financial / Banking": {
    badge: "border-cyan-200 dark:border-cyan-800 bg-cyan-50 dark:bg-cyan-950/40 text-cyan-800 dark:text-cyan-300",
    icon: "🏦",
    title: "Financial / Banking"
  },
  "Gaming": {
    badge: "border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300",
    icon: "🎰",
    title: "Gaming / Betting"
  },
  "Gaming / Betting": {
    badge: "border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300",
    icon: "🎰",
    title: "Gaming / Betting"
  },
  "Authentication": {
    badge: "border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300",
    icon: "🔐",
    title: "Authentication / PII"
  },
  "Authentication / PII": {
    badge: "border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300",
    icon: "🔐",
    title: "Authentication / PII"
  },
  "Crypto": {
    badge: "border-purple-200 dark:border-purple-800 bg-purple-50 dark:bg-purple-950/40 text-purple-800 dark:text-purple-300",
    icon: "🪙",
    title: "Crypto Assets"
  },
  "Rewards": {
    badge: "border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300",
    icon: "🎁",
    title: "Incentives / Promos"
  },
  "Incentives / Promos": {
    badge: "border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300",
    icon: "🎁",
    title: "Incentives / Promos"
  },
  "Legal": {
    badge: "border-indigo-200 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-800 dark:text-indigo-300",
    icon: "⚖️",
    title: "Legal & Regulatory"
  },
  "Social": {
    badge: "border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200",
    icon: "💬",
    title: "Support & Social"
  },
};

const METRIC_CONFIG: Record<string, { color: string; badge: string; icon: string }> = {
  "Banking Context": {
    color: "#0891B2", // Cyan-600
    badge: "bg-cyan-50 text-cyan-700 border-cyan-200 dark:bg-cyan-950/50 dark:text-cyan-300 dark:border-cyan-800",
    icon: "🏦"
  },
  "Crypto Context": {
    color: "#7C3AED", // Purple-600
    badge: "bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-950/50 dark:text-purple-300 dark:border-purple-800",
    icon: "₿"
  },
  "Transaction Likely": {
    color: "#DC2626", // Red-600
    badge: "bg-red-50 text-red-700 border-red-200 dark:bg-red-950/50 dark:text-red-300 dark:border-red-800",
    icon: "⚡"
  },
  "Tx Executed": {
    color: "#059669", // Emerald-600
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800",
    icon: "✓"
  },
  "Betting Score": {
    color: "#D97706", // Amber-600
    badge: "bg-amber-50 text-amber-700 border-amber-200 dark:bg-amber-950/50 dark:text-amber-300 dark:border-amber-800",
    icon: "🎯"
  }
};

function parseAiSummary(text: string) {
  if (!text) {
    return {
      bettingSignals: [],
      transactionSignals: [],
      summaryText: ""
    };
  }

  const bettingSignals: string[] = [];
  const transactionSignals: string[] = [];
  const summaryLines: string[] = [];
  let inSummary = false;

  for (const rawLine of text.split("\n")) {
    const trimmed = rawLine.trim();
    if (!trimmed) continue;

    if (/screenshot summary/i.test(trimmed) || /summary/i.test(trimmed)) {
      inSummary = true;
      continue;
    }

    if (inSummary) {
      summaryLines.push(trimmed.replace(/^[\*\-\•\#]+\s*/, ""));
      continue;
    }

    const betMatch = trimmed.match(/betting signals?:\*?\*?\s*(.*)$/i);
    if (betMatch) {
      const items = betMatch[1].split(",").map(s => s.replace(/[\*\_\`]/g, "").trim()).filter(Boolean);
      bettingSignals.push(...items);
      continue;
    }

    const txMatch = trimmed.match(/transaction signals?:\*?\*?\s*(.*)$/i);
    if (txMatch) {
      const items = txMatch[1].split(",").map(s => s.replace(/[\*\_\`]/g, "").trim()).filter(Boolean);
      transactionSignals.push(...items);
      continue;
    }

    if (!trimmed.toLowerCase().includes("extracted keywords") && !trimmed.startsWith("*") && !trimmed.startsWith("#")) {
      summaryLines.push(trimmed);
    }
  }

  return {
    bettingSignals: Array.from(new Set(bettingSignals)),
    transactionSignals: Array.from(new Set(transactionSignals)),
    summaryText: summaryLines.join(" ").replace(/[\*\_]/g, "").trim()
  };
}

export function SegmentExplorerTab({ metrics, summaryData, taskId }: { metrics: any, summaryData: any, taskId?: string }) {
  const [segIdx, setSegIdx] = useState(0);

  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || summaryData?.metadata?.task_id || "227";
  const verdicts = metrics?.verdicts || [];

  useEffect(() => {
    setSegIdx(0);
  }, [activeTaskId, verdicts.length]);

  if (!metrics || !summaryData || verdicts.length === 0) return null;

  const safeSegIdx = (segIdx >= 0 && segIdx < verdicts.length) ? segIdx : 0;
  const seg = verdicts[safeSegIdx];
  if (!seg) return null;

  const downloadPdf = () => {
    window.open(`/api/analyses/${activeTaskId}/export/pdf`, '_blank');
  };

  const detectedCategories = getSegmentCategories(seg);
  const totalKeywords = Object.values(detectedCategories).flat().length;
  const aiParsed = parseAiSummary(seg?.ai_summary || "");

  const durationSec = (typeof seg?.end_time === "number" && typeof seg?.start_time === "number")
    ? Math.max(0, seg.end_time - seg.start_time).toFixed(1)
    : "11.0";

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Segment Controls */}
      <div className="flex items-center justify-between bg-white dark:bg-slate-900 p-4 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs">
        <div className="flex items-center gap-3">
          <Button
            variant="outline"
            size="sm"
            onClick={() => setSegIdx(Math.max(0, segIdx - 1))}
            disabled={segIdx === 0}
            className="font-semibold text-xs border-slate-200"
          >
            <ArrowLeft className="w-3.5 h-3.5 mr-1.5" /> Previous
          </Button>

          <select
            className="h-9 rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 px-3 py-1 text-xs focus:outline-none focus:ring-2 focus:ring-slate-900 font-mono font-bold text-slate-800 dark:text-slate-100"
            value={safeSegIdx}
            onChange={(e) => setSegIdx(Number(e.target.value))}
          >
            {verdicts.map((v: any, i: number) => (
              <option key={v.id || i} value={i}>
                Seg {(i + 1).toString().padStart(3, '0')} | {formatTimeWindowMinSec(v.start_time, v.end_time)}
              </option>
            ))}
          </select>

          <Button
            variant="outline"
            size="sm"
            onClick={() => setSegIdx(Math.max(0, safeSegIdx - 1))}
            disabled={safeSegIdx === 0}
            className="font-semibold text-xs border-slate-200"
          >
            <ArrowLeft className="w-3.5 h-3.5 mr-1.5" /> Previous
          </Button>

          <Button
            variant="outline"
            size="sm"
            onClick={() => setSegIdx(Math.min(verdicts.length - 1, safeSegIdx + 1))}
            disabled={safeSegIdx >= verdicts.length - 1}
            className="font-semibold text-xs border-slate-200"
          >
            Next <ArrowRight className="w-3.5 h-3.5 ml-1.5" />
          </Button>
        </div>

        <Button variant="default" size="sm" className="bg-red-600 hover:bg-red-700 text-white font-bold text-xs shadow-xs gap-1.5" onClick={downloadPdf}>
          <Download className="w-3.5 h-3.5" /> Master PDF (All Segments)
        </Button>
      </div>

      {/* Segment Details */}
      {seg && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
          {/* Left Column: OmniParser Visual AI Grounding & Extraction Inspector */}
          <div className="xl:col-span-5">
            <OmniParserInspectorPanel
              taskId={activeTaskId}
              frameUrl={seg.proof_frame}
              segmentIndex={seg.segment_index || safeSegIdx + 1}
              ocrFallbackText={seg.ocr_text}
            />
          </div>

          {/* Right Column: Classification, Video Sync, Proof Frame & Signals */}
          <div className="xl:col-span-7 grid grid-cols-1 gap-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Classification Engine Card with Vibrant Colored Bars */}
            <Card className="shadow-xs border-slate-200 dark:border-slate-800 overflow-hidden">
              <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-900/50">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-xs font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wider font-mono">
                    Classification Engine
                  </CardTitle>
                  <span className="text-[11px] font-mono font-semibold text-slate-400">
                    Segment #{seg.segment_index || safeSegIdx + 1}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="pt-5 pb-6 space-y-4">
                <MetricBar label="Banking Context" score={seg.banking_context} />
                <MetricBar label="Crypto Context" score={seg.crypto_context} />
                <MetricBar label="Transaction Likely" score={seg.transaction_likely} />
                <MetricBar label="Tx Executed" score={seg.transaction_executed || 0} />
                <MetricBar label="Betting Score" score={metrics.betScores?.[safeSegIdx] || 0} />
              </CardContent>
            </Card>

            <Card className="shadow-xs border-slate-200 dark:border-slate-800 overflow-hidden">
              <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-900/50">
                <CardTitle className="text-xs font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wider font-mono">
                  Video Playback Sync
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4">
                <div className="bg-slate-950 rounded-lg aspect-video flex items-center justify-center relative overflow-hidden shadow-inner">
                  <video
                    className="w-full h-full object-contain"
                    controls
                    key={summaryData.original_filename}
                    src={`/uploads/${summaryData.original_filename}#t=${seg.start_time}`}
                  />
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Proof Frame Card & Detected Categories */}
          <Card className="shadow-xs border-slate-200 dark:border-slate-800 overflow-hidden">
            <CardHeader className="bg-slate-50/80 dark:bg-slate-900/80 border-b border-slate-100 dark:border-slate-800 py-3 px-5 flex flex-row items-center justify-between">
              <div className="flex items-center gap-2">
                <CardTitle className="text-xs font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wider font-mono">
                  Proof Frame
                </CardTitle>
                <span className="text-[11px] font-mono text-slate-400 bg-white dark:bg-slate-800 px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700">
                  Frame @ {formatTimePoint((seg.start_time || 0) + 5.0)} (Window: {formatTimeWindowMinSec(seg.start_time, seg.end_time)})
                </span>
              </div>
              {seg.proof_frame && (
                <a
                  href={`/${seg.proof_frame}`}
                  download={`segment_${seg.segment_index || safeSegIdx + 1}_proof.jpg`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-600 hover:text-slate-900 bg-white border border-slate-200 px-2.5 py-1 rounded shadow-2xs transition-colors"
                >
                  <Download className="w-3 h-3" /> Save Proof Frame
                </a>
              )}
            </CardHeader>
            <div className="bg-slate-950 p-2 flex justify-center min-h-[320px] items-center">
              {seg.proof_frame ? (
                <img
                  src={`/${seg.proof_frame}`}
                  alt="Proof Frame"
                  className="max-h-[580px] w-auto object-contain shadow-2xl rounded-sm"
                  onError={(e: any) => {
                    if (!e.target.src.includes('/outputs/')) {
                      e.target.src = `/outputs/${activeTaskId}/frames/frame${seg.segment_index || safeSegIdx + 1}_annotated.jpg`;
                    }
                  }}
                />
              ) : (
                <span className="text-xs text-slate-500 italic">No proof frame available</span>
              )}
            </div>

            <CardContent className="p-5 space-y-6">
              {/* Category Badges Group */}
              <div className="space-y-3">
                <div className="flex items-center justify-between pb-1 border-b border-slate-100 dark:border-slate-800">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="w-4 h-4 text-amber-500" />
                    <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider font-mono">
                      Detected Categories & Keywords
                    </h4>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-[11px] font-mono text-slate-400">
                      Aggregated across {formatDurationMinSec(Number(durationSec))} window
                    </span>
                    <span className="text-[11px] font-mono font-bold text-emerald-700 dark:text-emerald-400 bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 rounded-full border border-emerald-200 dark:border-emerald-800">
                      {totalKeywords} keywords identified
                    </span>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                  {Object.entries(detectedCategories).map(([cat, words]) => {
                    const st = CATEGORY_STYLES[cat] || {
                      badge: "border-slate-200 bg-slate-50 text-slate-800 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200",
                      icon: "📌",
                      title: cat
                    };
                    return (
                      <div
                        key={cat}
                        className={cn("p-3 rounded-xl border flex flex-col justify-between shadow-2xs gap-2", st.badge)}
                      >
                        <div className="flex items-center justify-between">
                          <span className="text-xs font-bold flex items-center gap-1.5">
                            <span>{st.icon}</span>
                            <span>{st.title}</span>
                          </span>
                          <span className="text-[10px] font-mono font-semibold px-1.5 py-0.2 rounded-full bg-white/70 dark:bg-black/30 border border-current">
                            {words.length} hits
                          </span>
                        </div>
                        <div className="flex flex-wrap gap-1">
                          {words.map((w, wi) => (
                            <span
                              key={wi}
                              className="text-[11px] font-mono px-2 py-0.5 bg-white/90 dark:bg-black/40 rounded-md font-semibold border border-current/20 shadow-2xs"
                            >
                              {w}
                            </span>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Vision Intelligence Summary Card */}
              {seg.ai_summary && (
                <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden bg-slate-50/40 dark:bg-slate-900/40 shadow-xs">
                  <div className="px-4 py-3 bg-gradient-to-r from-sky-50 via-indigo-50/50 to-transparent dark:from-sky-950/40 dark:via-indigo-950/20 dark:to-transparent border-b border-slate-200/80 dark:border-slate-800 flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Sparkles className="w-4 h-4 text-sky-600 dark:text-sky-400" />
                      <h4 className="text-xs font-bold text-slate-800 dark:text-slate-200 uppercase tracking-wider font-mono">
                        Vision Model Intelligence & Assessment
                      </h4>
                    </div>
                    <span className="text-[10px] font-mono font-bold text-sky-700 bg-sky-100 dark:bg-sky-900/60 px-2 py-0.5 rounded-full border border-sky-200 dark:border-sky-800">
                      Segment #{seg.segment_index || safeSegIdx + 1}
                    </span>
                  </div>

                  <div className="p-4 space-y-4">
                    {/* Extracted Signals Grid */}
                    {(aiParsed.bettingSignals.length > 0 || aiParsed.transactionSignals.length > 0) && (
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                        {aiParsed.bettingSignals.length > 0 && (
                          <div className="bg-amber-50/60 dark:bg-amber-950/30 border border-amber-200/80 dark:border-amber-800/60 rounded-xl p-3 space-y-2">
                            <div className="flex items-center justify-between">
                              <span className="text-xs font-bold text-amber-900 dark:text-amber-300 flex items-center gap-1.5">
                                <Target className="w-3.5 h-3.5 text-amber-600" />
                                Betting Signals
                              </span>
                              <span className="text-[10px] font-mono font-bold text-amber-800 bg-amber-100/90 dark:bg-amber-900/60 px-2 py-0.5 rounded-full">
                                {aiParsed.bettingSignals.length} tags
                              </span>
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {aiParsed.bettingSignals.map((sig, i) => (
                                <span
                                  key={i}
                                  className="text-[11px] font-mono font-semibold px-2 py-0.5 bg-white dark:bg-slate-900 text-amber-900 dark:text-amber-200 border border-amber-200 dark:border-amber-800 rounded-md shadow-2xs"
                                >
                                  {sig}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}

                        {aiParsed.transactionSignals.length > 0 && (
                          <div className="bg-rose-50/60 dark:bg-rose-950/30 border border-rose-200/80 dark:border-rose-800/60 rounded-xl p-3 space-y-2">
                            <div className="flex items-center justify-between">
                              <span className="text-xs font-bold text-rose-900 dark:text-rose-300 flex items-center gap-1.5">
                                <CreditCard className="w-3.5 h-3.5 text-rose-600" />
                                Transaction Signals
                              </span>
                              <span className="text-[10px] font-mono font-bold text-rose-800 bg-rose-100/90 dark:bg-rose-900/60 px-2 py-0.5 rounded-full">
                                {aiParsed.transactionSignals.length} tags
                              </span>
                            </div>
                            <div className="flex flex-wrap gap-1.5">
                              {aiParsed.transactionSignals.map((sig, i) => (
                                <span
                                  key={i}
                                  className="text-[11px] font-mono font-semibold px-2 py-0.5 bg-white dark:bg-slate-900 text-rose-900 dark:text-rose-200 border border-rose-200 dark:border-rose-800 rounded-md shadow-2xs"
                                >
                                  {sig}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    )}

                    {/* Screenshot Narrative / Legal Implications */}
                    {aiParsed.summaryText && (
                      <div className="bg-white dark:bg-slate-900 border-l-4 border-l-indigo-600 border border-slate-200/80 dark:border-slate-800 rounded-r-xl p-3.5 space-y-1.5 shadow-2xs">
                        <div className="text-[11px] font-bold text-indigo-950 dark:text-indigo-300 uppercase tracking-wider flex items-center gap-1.5 font-mono">
                          <FileText className="w-3.5 h-3.5 text-indigo-600" />
                          <span>Screenshot Summary</span>
                        </div>
                        <p className="text-xs text-slate-700 dark:text-slate-300 leading-relaxed font-normal">
                          {aiParsed.summaryText}
                        </p>
                      </div>
                    )}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
          </div>
        </div>
      )}
    </div>
  );
}

function MetricBar({ label, score }: { label: string, score: number }) {
  const safeScore = Math.min(Math.max(score || 0, 0), 100);
  const cfg = METRIC_CONFIG[label] || {
    color: "#3B82F6",
    badge: "bg-blue-50 text-blue-700 border-blue-200",
    icon: "📊"
  };

  return (
    <div className="space-y-1.5">
      <div className="flex justify-between text-xs font-semibold items-center">
        <div className="flex items-center gap-1.5">
          <span>{cfg.icon}</span>
          <span className="text-slate-700 dark:text-slate-200 font-medium">{label}</span>
        </div>
        <span className={cn("font-mono font-bold text-[11px] px-2 py-0.5 rounded-full border shadow-2xs", cfg.badge)}>
          {safeScore.toFixed(1)}%
        </span>
      </div>
      <div className="w-full h-2.5 bg-slate-100 dark:bg-slate-800 rounded-full overflow-hidden shadow-inner p-[1px]">
        <div
          className="h-full rounded-full transition-all duration-500 ease-out shadow-xs"
          style={{ width: `${safeScore}%`, backgroundColor: cfg.color }}
        />
      </div>
    </div>
  );
}
