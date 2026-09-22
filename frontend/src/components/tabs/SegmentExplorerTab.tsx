import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import { ArrowLeft, ArrowRight, Download, AlertTriangle, FileText, ChevronDown, ChevronUp } from "lucide-react";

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

const CATEGORY_COLORS: Record<string, string> = {
  "Financial": "border-cyan-200 dark:border-cyan-800 bg-cyan-50 dark:bg-cyan-950/40 text-cyan-800 dark:text-cyan-300",
  "Financial / Banking": "border-cyan-200 dark:border-cyan-800 bg-cyan-50 dark:bg-cyan-950/40 text-cyan-800 dark:text-cyan-300",
  "Gaming": "border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300",
  "Gaming / Betting": "border-amber-200 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/40 text-amber-800 dark:text-amber-300",
  "Authentication": "border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300",
  "Authentication / PII": "border-emerald-200 dark:border-emerald-800 bg-emerald-50 dark:bg-emerald-950/40 text-emerald-800 dark:text-emerald-300",
  "Crypto": "border-purple-200 dark:border-purple-800 bg-purple-50 dark:bg-purple-950/40 text-purple-800 dark:text-purple-300",
  "Rewards": "border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300",
  "Incentives / Promos": "border-rose-200 dark:border-rose-800 bg-rose-50 dark:bg-rose-950/40 text-rose-800 dark:text-rose-300",
  "Legal": "border-indigo-200 dark:border-indigo-800 bg-indigo-50 dark:bg-indigo-950/40 text-indigo-800 dark:text-indigo-300",
  "Social": "border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 text-slate-800 dark:text-slate-200",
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

export function SegmentExplorerTab({ metrics, summaryData, taskId }: { metrics: any, summaryData: any, taskId?: string }) {
  const [segIdx, setSegIdx] = useState(0);
  const [showSummary, setShowSummary] = useState(false);

  if (!metrics || !summaryData) return null;
  const verdicts = metrics.verdicts || [];

  if (verdicts.length === 0) return null;
  const seg = verdicts[segIdx];
  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || summaryData?.metadata?.task_id || "227";

  const downloadPdf = () => {
    window.open(`/api/analyses/${activeTaskId}/export/pdf`, '_blank');
  };

  const detectedCategories = getSegmentCategories(seg);
  const totalKeywords = Object.values(detectedCategories).flat().length;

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
            value={segIdx}
            onChange={(e) => setSegIdx(Number(e.target.value))}
          >
            {verdicts.map((v: any, i: number) => (
              <option key={v.id || i} value={i}>
                Seg {(i + 1).toString().padStart(3, '0')} | {(v.start_time || 0).toFixed(2)}s - {(v.end_time || 0).toFixed(2)}s
              </option>
            ))}
          </select>

          <Button 
            variant="outline"
            size="sm"
            onClick={() => setSegIdx(Math.min(verdicts.length - 1, segIdx + 1))}
            disabled={segIdx === verdicts.length - 1}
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
        <div className="grid grid-cols-1 gap-6">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Classification Engine Card with Vibrant Colored Bars */}
            <Card className="shadow-xs border-slate-200 dark:border-slate-800 overflow-hidden">
              <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80 bg-slate-50/50 dark:bg-slate-900/50">
                <div className="flex items-center justify-between">
                  <CardTitle className="text-xs font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wider font-mono">
                    Classification Engine
                  </CardTitle>
                  <span className="text-[11px] font-mono font-semibold text-slate-400">
                    Segment #{seg.segment_index || segIdx + 1}
                  </span>
                </div>
              </CardHeader>
              <CardContent className="pt-5 pb-6 space-y-4">
                <MetricBar label="Banking Context" score={seg.banking_context} />
                <MetricBar label="Crypto Context" score={seg.crypto_context} />
                <MetricBar label="Transaction Likely" score={seg.transaction_likely} />
                <MetricBar label="Tx Executed" score={seg.transaction_executed || 0} />
                <MetricBar label="Betting Score" score={metrics.betScores?.[segIdx] || 0} />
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
              <CardTitle className="text-xs font-bold text-slate-600 dark:text-slate-400 uppercase tracking-wider font-mono">
                Forensic Proof Frame
              </CardTitle>
              {seg.proof_frame && (
                <a 
                  href={`/${seg.proof_frame}`} 
                  download={`segment_${seg.segment_index || segIdx + 1}_proof.jpg`}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-slate-600 hover:text-slate-900 bg-white border border-slate-200 px-2 py-1 rounded shadow-2xs"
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
                      e.target.src = `/outputs/${activeTaskId}/frames/frame${seg.segment_index || segIdx + 1}_annotated.jpg`;
                    }
                  }}
                />
              ) : (
                <span className="text-xs text-slate-500 italic">No proof frame available</span>
              )}
            </div>
            <CardContent className="p-5 space-y-4">
              {/* Detected Categories in OCR & Signal Intelligence */}
              <div>
                <div className="flex items-center justify-between mb-3">
                  <h4 className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider flex items-center gap-1.5 font-mono">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-500" /> Detected Categories & Keywords
                  </h4>
                  <span className="text-[11px] font-mono font-semibold text-slate-500 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-full">
                    {totalKeywords} keywords identified
                  </span>
                </div>

                <div className="flex flex-wrap gap-2.5">
                  {Object.entries(detectedCategories).map(([cat, words]) => {
                    const colorCls = CATEGORY_COLORS[cat] || "border-slate-200 bg-slate-50 text-slate-800 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200";
                    return (
                      <div 
                        key={cat} 
                        className={cn("text-xs py-1 px-3 rounded-lg border font-medium flex items-center gap-1.5 shadow-2xs", colorCls)}
                      >
                        <span className="font-bold tracking-tight">{cat}:</span>
                        <span className="font-mono text-[11px]">{words.join(", ")}</span>
                      </div>
                    );
                  })}
                  {totalKeywords === 0 && (
                    <span className="text-xs text-slate-400 italic">No categorized keywords identified in this segment.</span>
                  )}
                </div>
              </div>

              {/* AI Vision Intelligence & Summary Collapsible */}
              {seg.ai_summary && (
                <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden mt-3">
                  <button
                    onClick={() => setShowSummary(!showSummary)}
                    className="w-full flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-900/60 hover:bg-slate-100 transition-colors text-left text-xs font-bold text-slate-700 dark:text-slate-300"
                  >
                    <div className="flex items-center gap-2">
                      <FileText className="w-3.5 h-3.5 text-slate-500" />
                      <span>Vision Model Evidence Summary & Extracted Signals</span>
                    </div>
                    <div className="flex items-center gap-2 text-slate-500">
                      {showSummary ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </div>
                  </button>

                  {showSummary && (
                    <div className="p-4 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-300 text-xs font-['Inter'] leading-relaxed whitespace-pre-wrap border-t border-slate-100 dark:border-slate-800">
                      {seg.ai_summary}
                    </div>
                  )}
                </div>
              )}
            </CardContent>
          </Card>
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
