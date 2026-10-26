import { useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { 
  Download, 
  Printer, 
  AlertTriangle, 
  CheckCircle, 
  ShieldAlert, 
  FileText, 
  ArrowRight, 
  Table, 
  Shield, 
  RefreshCw, 
  Code,
  ExternalLink,
  CheckCircle2,
  Lock,
  Layers,
  Activity,
  CreditCard,
  Eye,
  BarChart3,
  QrCode,
  Landmark,
  Target,
  User
} from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn, formatTime } from "@/lib/utils";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

function getSegEvidenceSnippet(seg: any): string {
  if (!seg) return "No evidence text";
  if (seg.ocr_text && seg.ocr_text.trim().length > 0) {
    return seg.ocr_text.trim();
  }
  
  const hits: string[] = [];
  if (seg.categorized_hits && typeof seg.categorized_hits === "object") {
    for (const [cat, words] of Object.entries(seg.categorized_hits)) {
      if (Array.isArray(words) && words.length > 0) {
        hits.push(`${cat}: ${words.slice(0, 3).join(", ")}`);
      }
    }
  }
  if (hits.length > 0) {
    return hits.join(" | ");
  }

  if (Array.isArray(seg.banking_hits) && seg.banking_hits.length > 0) {
    return "Banking: " + seg.banking_hits.slice(0, 4).join(", ");
  }
  if (Array.isArray(seg.crypto_hits) && seg.crypto_hits.length > 0) {
    return "Crypto: " + seg.crypto_hits.slice(0, 4).join(", ");
  }

  if (seg.ai_summary) {
    const firstLine = seg.ai_summary.split("\n").find((l: string) => l.trim().length > 20 && !l.startsWith("*") && !l.startsWith("#"));
    if (firstLine) return firstLine.replace(/[\*\_]/g, "").trim();
  }

  return "Standard UI Navigation (No major triggers)";
}

export function ReportsTab({ summaryData, taskId }: { summaryData: any; taskId?: string }) {
  if (!summaryData) return null;

  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || summaryData?.metadata?.task_id || "227";
  const reportFileName = (ext: string) => summaryData?.report_id ? `${summaryData.report_id.replace(/\//g, '_')}.${ext}` : undefined;
  const [isDispatching, setIsDispatching] = useState(false);
  const [exportingFmt, setExportingFmt] = useState<string | null>(null);

  const handleExportFeedback = (fmt: string) => {
    setExportingFmt(fmt);
    toast.success(`Exporting ${fmt.toUpperCase()} report...`);
    setTimeout(() => setExportingFmt(null), 1500);
  };

  const handlePrint = () => {
    window.print();
  };

  const handleDispatch = async () => {
    setIsDispatching(true);
    try {
      const res = await axios.post(`/api/v1/ingestion/callbacks/retry/${activeTaskId}`);
      if (res.data && res.data.success) {
        toast.success("✅ Callback delivered successfully to OG-PRATS!");
      } else {
        const preview = res.data?.response_preview || "Unknown server response";
        const status = res.data?.http_status || "Error";
        toast.error(`❌ OG-PRATS: ${status} — ${preview}`);
      }
    } catch (err: any) {
      toast.error("Retry failed: " + (err.response?.data?.detail || err.message));
    } finally {
      setIsDispatching(false);
    }
  };

  // Verdict & Metric calculations
  const verdicts = summaryData.segment_verdicts || [];
  const betScores = summaryData.betting_segment_scores || [];
  const betTx = summaryData.betting_transaction_attribution || [];
  const cryptoTx = summaryData.crypto_betting_attribution || [];

  const qrSegments = verdicts.filter((s: any) => s.qr_detected);
  const bankingSegs = verdicts.filter((s: any) => (s.banking_context || 0) > 40);

  const hasBetting = betScores.some((s: number) => s > 40);
  const hasTransactions = betTx.length > 0 || cryptoTx.length > 0;
  
  let verdictStatus = "PASS";
  let verdictTitle = "LOW RISK - No Major Violations Detected";
  let verdictColor = "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-900 dark:text-emerald-200 border-emerald-200 dark:border-emerald-800";
  let VerdictIcon = CheckCircle;

  if (hasBetting && hasTransactions) {
    verdictStatus = "FAIL";
    verdictTitle = "CRITICAL RISK - Illegal Wagering Platform with Active Cashier Flows";
    verdictColor = "bg-rose-50 dark:bg-rose-950/40 text-rose-950 dark:text-rose-200 border-rose-200 dark:border-rose-800";
    VerdictIcon = ShieldAlert;
  } else if (hasBetting || hasTransactions || qrSegments.length > 0 || bankingSegs.length > 0) {
    verdictStatus = "WARNING";
    verdictTitle = "MEDIUM RISK - Suspicious Gambling Keywords or Payment Mechanisms Identified";
    verdictColor = "bg-amber-50 dark:bg-amber-950/40 text-amber-950 dark:text-amber-200 border-amber-200 dark:border-amber-800";
    VerdictIcon = AlertTriangle;
  }

  // Key Evidence Table items
  const keyEvidence = verdicts.map((s: any, idx: number) => ({
    ...s,
    computed_bet_score: betScores[idx] || s.betting_score || 0
  })).filter((s: any) => 
    s.computed_bet_score > 30 || (s.transaction_likely || 0) > 30 || (s.banking_context || 0) > 40 || s.qr_detected || (s.transaction_executed || 0) > 0
  ).sort((a: any, b: any) => Math.max(b.transaction_likely || 0, b.computed_bet_score || 0) - Math.max(a.transaction_likely || 0, a.computed_bet_score || 0)).slice(0, 10);

  return (
    <div className="space-y-6 font-['Inter'] print:bg-white print:p-8" id="report-content">
      
      {/* Top Action Bar (Hidden in Print) */}
      <div className="flex flex-wrap items-center justify-between gap-3 bg-white dark:bg-slate-900 p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 shadow-xs print:hidden">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-500 font-mono">
          <Activity className="w-4 h-4 text-slate-400" />
          <span>EVIDENCE PACKAGE & REPORT DISPATCH</span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <a
            href={`/?task=${activeTaskId}&tab=court_report`}
            className="bg-indigo-600 hover:bg-indigo-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
            title="View complete Word DOCX assessment report before downloading"
          >
            <Eye className="w-3.5 h-3.5" /> Preview DOCX Format
          </a>
          <a
            href={`/api/analyses/${activeTaskId}/export/docx`}
            download={reportFileName("docx")}
            onClick={() => handleExportFeedback("word")}
            className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
          >
            <FileText className="w-3.5 h-3.5" /> Word (.docx)
          </a>
          <a
            href={`/api/analyses/${activeTaskId}/export/pdf`}
            download={reportFileName("pdf")}
            onClick={() => handleExportFeedback("pdf")}
            className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
          >
            <Download className="w-3.5 h-3.5" /> PDF Report
          </a>
          <a
            href={`/api/analyses/${activeTaskId}/export/html`}
            download={reportFileName("html")}
            onClick={() => handleExportFeedback("html")}
            className="bg-cyan-600 hover:bg-cyan-700 text-white font-bold text-xs px-3.5 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
          >
            <ExternalLink className="w-3.5 h-3.5" /> HTML View
          </a>
          <a
            href={`/api/analyses/${activeTaskId}/export/json`}
            download={reportFileName("json")}
            onClick={() => handleExportFeedback("json")}
            className="bg-purple-600 hover:bg-purple-700 text-white font-bold text-xs px-3 py-1.5 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
          >
            <Code className="w-3.5 h-3.5" /> JSON
          </a>
          <Button
            onClick={handleDispatch}
            disabled={isDispatching}
            size="sm"
            className="bg-red-600 hover:bg-red-700 text-white h-8 px-3 rounded-lg text-xs font-bold flex gap-1.5 shadow-xs"
          >
            <RefreshCw className={cn("w-3.5 h-3.5", isDispatching && "animate-spin")} /> Dispatch OG-PRATS
          </Button>
          <Button 
            onClick={handlePrint} 
            size="sm"
            variant="outline"
            className="h-8 px-3 rounded-lg text-xs font-semibold text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 flex gap-1.5"
          >
            <Printer className="w-3.5 h-3.5" /> Print
          </Button>
        </div>
      </div>

      {/* 1. Final Verdict Banner */}
      <div className={cn("p-5 rounded-xl border flex items-start gap-4 shadow-xs", verdictColor)}>
        <VerdictIcon className="w-7 h-7 shrink-0 mt-0.5" />
        <div className="flex-1 space-y-1.5">
          <div className="flex items-center justify-between">
            <span className="text-[11px] font-extrabold uppercase tracking-wider font-mono opacity-80">
              FINAL COMPLIANCE VERDICT: {verdictStatus}
            </span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-white/60 dark:bg-black/20 border border-current font-semibold">
              Task #{activeTaskId}
            </span>
          </div>
          <h2 className="text-lg font-black tracking-tight">{verdictTitle}</h2>
          <div className="flex flex-wrap items-center gap-2 pt-1 text-xs font-medium opacity-90">
            <span className="px-2 py-0.5 rounded bg-white/70 dark:bg-black/30 font-mono text-[11px] inline-flex items-center gap-1.5 font-bold">
              <User className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" /> Investigator: {summaryData?.investigator_name || "Satyam"}
            </span>
            <span className="px-2 py-0.5 rounded bg-white/70 dark:bg-black/30 font-mono text-[11px] inline-flex items-center gap-1.5">
              <BarChart3 className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" /> {verdicts.length} segments analyzed
            </span>
            <span className="px-2 py-0.5 rounded bg-white/70 dark:bg-black/30 font-mono text-[11px] inline-flex items-center gap-1.5">
              <QrCode className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400" /> {qrSegments.length} QR codes detected
            </span>
            <span className="px-2 py-0.5 rounded bg-white/70 dark:bg-black/30 font-mono text-[11px] inline-flex items-center gap-1.5">
              <Landmark className="w-3.5 h-3.5 text-indigo-600 dark:text-indigo-400" /> {bankingSegs.length} financial UI windows
            </span>
            <span className="px-2 py-0.5 rounded bg-white/70 dark:bg-black/30 font-mono text-[11px] inline-flex items-center gap-1.5">
              <Target className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" /> {hasBetting ? "Gambling Keywords Confirmed" : "No High-Confidence Wagering"}
            </span>
          </div>
        </div>
      </div>

      {/* 2. Key Evidence Findings + Attributed Transaction Flows (2 columns) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        
        {/* Left Column: Key Evidence Findings */}
        <div className="lg:col-span-7 space-y-2.5">
          <div className="flex items-center justify-between">
            <div className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider font-mono flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 text-amber-500" /> Key Evidence Findings
            </div>
            <span className="text-[11px] font-mono text-slate-400">
              Top key signals ({keyEvidence.length})
            </span>
          </div>

          <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden bg-white dark:bg-slate-900 shadow-xs">
            {keyEvidence.length > 0 ? (
              <div className="overflow-x-auto max-h-[460px] overflow-y-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-100 dark:border-slate-800 text-slate-600 dark:text-slate-300 font-bold sticky top-0 z-10">
                    <tr>
                      <th className="p-3 whitespace-nowrap">Time Window</th>
                      <th className="p-3">Signal</th>
                      <th className="p-3 text-center">Score</th>
                      <th className="p-3">Extracted Evidence Context</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-['Inter']">
                    {keyEvidence.map((seg: any, idx: number) => {
                      let signal = "Suspicious Flow";
                      let sigBadge = "bg-slate-100 text-slate-700 border-slate-200";
                      
                      if ((seg.transaction_executed || 0) > 50) {
                        signal = "Tx Executed";
                        sigBadge = "bg-emerald-50 text-emerald-700 border-emerald-200";
                      } else if (seg.qr_detected) {
                        signal = "QR Payment";
                        sigBadge = "bg-amber-50 text-amber-800 border-amber-200";
                      } else if ((seg.transaction_likely || 0) > 50) {
                        signal = "Transaction Flow";
                        sigBadge = "bg-rose-50 text-rose-700 border-rose-200";
                      } else if (seg.computed_bet_score > 40) {
                        signal = "Betting UI";
                        sigBadge = "bg-amber-50 text-amber-700 border-amber-200";
                      } else if ((seg.banking_context || 0) > 40) {
                        signal = "Banking UI";
                        sigBadge = "bg-cyan-50 text-cyan-700 border-cyan-200";
                      }
                      
                      const score = Math.max(seg.transaction_executed || 0, seg.transaction_likely || 0, seg.computed_bet_score || 0, seg.banking_context || 0);
                      const snippet = getSegEvidenceSnippet(seg);
                      
                      return (
                        <tr key={idx} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors">
                          <td className="p-3 text-slate-500 dark:text-slate-400 whitespace-nowrap font-mono text-[11px]">
                            {formatTime(seg.start_time)} – {formatTime(seg.end_time)}
                          </td>
                          <td className="p-3">
                            <span className={cn("px-2 py-0.5 rounded-md text-[10px] font-bold border font-mono whitespace-nowrap", sigBadge)}>
                              {signal}
                            </span>
                          </td>
                          <td className="p-3 text-center font-mono font-bold text-red-600 dark:text-red-400">
                            {score.toFixed(0)}%
                          </td>
                          <td className="p-3 text-slate-700 dark:text-slate-300 text-[11px] max-w-[260px] truncate" title={snippet}>
                            {snippet}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-8 text-center text-slate-400 font-mono text-xs">
                No critical violations identified in segment captures.
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Attributed Transaction Flows */}
        <div className="lg:col-span-5 space-y-2.5">
          <div className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider font-mono flex items-center gap-1.5">
            <Layers className="w-3.5 h-3.5 text-blue-500" /> Attributed Transaction Flows
          </div>
          
          <div className="space-y-3.5">
            {/* Fiat Flow Card */}
            <Card className="border-slate-200 dark:border-slate-800 shadow-xs">
              <CardHeader className="pb-2 pt-3.5 px-4 bg-slate-50/50 dark:bg-slate-900/50 border-b border-slate-100 dark:border-slate-800">
                <CardTitle className="text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 font-mono">
                  <CreditCard className="w-3.5 h-3.5 text-emerald-600" /> Fiat & Gateway Payment Flow
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-3">
                {betTx.length > 0 ? (
                  <div className="space-y-2.5">
                    {betTx.map((tx: any, i: number) => (
                      <div key={i} className="flex items-center gap-2 p-2.5 bg-slate-50 dark:bg-slate-800/60 rounded-lg border border-slate-200 dark:border-slate-700 text-xs">
                        <div className="text-center p-1.5 bg-white dark:bg-slate-900 rounded border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0">
                          <div className="text-[9px] font-bold text-slate-400 font-mono">BETTING UI</div>
                          <div className="font-mono text-xs font-bold text-amber-600">Detected</div>
                        </div>
                        <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        <div className="text-center p-1.5 bg-white dark:bg-slate-900 rounded border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0">
                          <div className="text-[9px] font-bold text-slate-400 font-mono">CASHIER / QR</div>
                          <div className="font-mono text-xs font-bold text-cyan-600">Scanned</div>
                        </div>
                        <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        <div className="text-center p-1.5 bg-red-50 dark:bg-red-950/40 rounded border border-red-200 dark:border-red-800 shadow-2xs flex-1">
                          <div className="text-[9px] font-bold text-red-800 dark:text-red-300 font-mono">TX ATTEMPT</div>
                          <div className="font-mono text-[11px] font-bold text-red-700 dark:text-red-400">{formatTime(tx.transaction_time)}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="py-4 text-center space-y-1">
                    <CheckCircle2 className="w-5 h-5 text-emerald-500 mx-auto" />
                    <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">No Unverified Fiat Flows</p>
                    <p className="text-[11px] text-slate-400">Payment gateways were observed in static/navigation context.</p>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Crypto Flow Card */}
            <Card className="border-slate-200 dark:border-slate-800 shadow-xs">
              <CardHeader className="pb-2 pt-3.5 px-4 bg-slate-50/50 dark:bg-slate-900/50 border-b border-slate-100 dark:border-slate-800">
                <CardTitle className="text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5 font-mono">
                  <Lock className="w-3.5 h-3.5 text-purple-600" /> Cryptocurrency Settlement Flow
                </CardTitle>
              </CardHeader>
              <CardContent className="p-4 pt-3">
                {cryptoTx.length > 0 ? (
                  <div className="space-y-2.5">
                    {cryptoTx.map((tx: any, i: number) => {
                      const isLinked = tx.decision === 'LINKED';
                      return (
                        <div key={i} className="flex items-center gap-2 p-2.5 bg-slate-50 dark:bg-slate-800/60 rounded-lg border border-slate-200 dark:border-slate-700 text-xs">
                          <div className="text-center p-1.5 bg-white dark:bg-slate-900 rounded border border-slate-200 dark:border-slate-700 shadow-2xs shrink-0">
                            <div className="text-[9px] font-bold text-slate-400 font-mono">CRYPTO CONTEXT</div>
                            <div className="font-mono text-xs font-bold text-purple-600">{tx.crypto_support?.toFixed(0)}%</div>
                          </div>
                          <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <div className={cn("text-center p-1.5 rounded border shadow-2xs flex-1", isLinked ? "bg-red-50 dark:bg-red-950/40 border-red-200 dark:border-red-800" : "bg-amber-50 dark:bg-amber-950/40 border-amber-200 dark:border-amber-800")}>
                            <div className={cn("text-[9px] font-bold font-mono", isLinked ? "text-red-800 dark:text-red-300" : "text-amber-800 dark:text-amber-300")}>
                              VERDICT: {tx.decision}
                            </div>
                            <div className={cn("font-mono text-xs font-bold", isLinked ? "text-red-700 dark:text-red-400" : "text-amber-700 dark:text-amber-400")}>
                              Conf: {tx.confidence}%
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="py-4 text-center space-y-1">
                    <CheckCircle2 className="w-5 h-5 text-purple-500 mx-auto" />
                    <p className="text-xs font-semibold text-slate-700 dark:text-slate-300">No Direct Crypto Settlement</p>
                    <p className="text-[11px] text-slate-400">Tokens detected in banner/footer references without wallet prompt.</p>
                  </div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>

      {/* 3. Raw Data Audit Logs */}
      <div className="space-y-3 print:hidden">
        <div className="text-xs font-bold text-slate-700 dark:text-slate-300 uppercase tracking-wider font-mono flex items-center gap-1.5">
          <Table className="w-4 h-4 text-slate-500" /> Raw Audit Logs & Evidence Ledger
        </div>

        <Tabs defaultValue="ledger" className="w-full">
          <TabsList className="grid grid-cols-4 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl">
            <TabsTrigger value="ledger" className="text-xs font-bold data-[state=active]:bg-white dark:data-[state=active]:bg-slate-900 rounded-lg">Segment Ledger</TabsTrigger>
            <TabsTrigger value="fiat" className="text-xs font-bold data-[state=active]:bg-white dark:data-[state=active]:bg-slate-900 rounded-lg">Fiat Audit</TabsTrigger>
            <TabsTrigger value="crypto" className="text-xs font-bold data-[state=active]:bg-white dark:data-[state=active]:bg-slate-900 rounded-lg">Crypto Audit</TabsTrigger>
            <TabsTrigger value="reports" className="text-xs font-bold data-[state=active]:bg-white dark:data-[state=active]:bg-slate-900 rounded-lg">Reports & Exports</TabsTrigger>
          </TabsList>

          {/* TAB 1: Segment Ledger */}
          <TabsContent value="ledger" className="mt-3">
            <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-x-auto bg-white dark:bg-slate-900 max-h-[500px] overflow-y-auto shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/80 border-b border-slate-200 dark:border-slate-800 text-slate-600 dark:text-slate-300 font-bold sticky top-0 z-10 shadow-2xs font-mono text-[11px]">
                  <tr>
                    <th className="p-3 whitespace-nowrap">Seg # (Time)</th>
                    <th className="p-3">Extracted Evidence</th>
                    <th className="p-3 text-center">Bank %</th>
                    <th className="p-3 text-center">Crypto %</th>
                    <th className="p-3 text-center">Tx Likely %</th>
                    <th className="p-3 text-center">Tx Exec %</th>
                    <th className="p-3 text-center">Bet Score</th>
                    <th className="p-3 text-center">QR?</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/60 font-mono text-xs">
                  {verdicts.map((seg: any, idx: number) => {
                    const bScore = betScores[idx] || 0;
                    const snippet = getSegEvidenceSnippet(seg);
                    return (
                      <tr key={idx} className="hover:bg-slate-50 dark:hover:bg-slate-800/40 transition-colors">
                        <td className="p-3 text-slate-500 whitespace-nowrap">
                          <span className="font-bold text-slate-900 dark:text-slate-100">#{seg.segment_index || idx + 1}</span> <br/>
                          <span className="text-[10px] text-slate-400">{formatTime(seg.start_time)} – {formatTime(seg.end_time)}</span>
                        </td>
                        <td className="p-3 text-slate-700 dark:text-slate-300 max-w-[280px] truncate font-['Inter'] text-[11px]" title={snippet}>
                          {snippet}
                        </td>
                        <td className={`p-3 text-center ${seg.banking_context > 40 ? 'text-cyan-700 dark:text-cyan-300 font-bold bg-cyan-50/80 dark:bg-cyan-950/40' : 'text-slate-400'}`}>
                          {seg.banking_context || 0}%
                        </td>
                        <td className={`p-3 text-center ${seg.crypto_context > 40 ? 'text-purple-700 dark:text-purple-300 font-bold bg-purple-50/80 dark:bg-purple-950/40' : 'text-slate-400'}`}>
                          {seg.crypto_context || 0}%
                        </td>
                        <td className={`p-3 text-center ${seg.transaction_likely > 40 ? 'text-red-700 dark:text-red-300 font-bold bg-red-50/80 dark:bg-red-950/40' : 'text-slate-400'}`}>
                          {seg.transaction_likely || 0}%
                        </td>
                        <td className={`p-3 text-center ${seg.transaction_executed > 40 ? 'text-emerald-700 dark:text-emerald-300 font-bold bg-emerald-50/80 dark:bg-emerald-950/40' : 'text-slate-400'}`}>
                          {seg.transaction_executed || 0}%
                        </td>
                        <td className={`p-3 text-center ${bScore > 40 ? 'text-amber-700 dark:text-amber-300 font-bold bg-amber-50/80 dark:bg-amber-950/40' : 'text-slate-400'}`}>
                          {bScore}%
                        </td>
                        <td className="p-3 text-center">
                          {seg.qr_detected ? (
                            <span className="bg-amber-100 text-amber-900 border border-amber-200 px-2 py-0.5 rounded text-[10px] font-bold">
                              QR
                            </span>
                          ) : (
                            <span className="text-slate-300">-</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 2: Fiat Audit */}
          <TabsContent value="fiat" className="mt-3">
             <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-x-auto bg-white dark:bg-slate-900 max-h-[500px] overflow-y-auto shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold sticky top-0 z-10 shadow-2xs font-mono">
                  <tr>
                    <th className="p-3">Time Window</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Linked to Wagering?</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800 font-mono">
                  {betTx.length > 0 ? (
                    betTx.map((tx: any, idx: number) => (
                      <tr key={idx} className={tx.transaction_used_for_betting ? 'bg-red-50 dark:bg-red-950/40' : ''}>
                        <td className="p-3 text-slate-700 dark:text-slate-300 font-bold">{formatTime(tx.transaction_time)}</td>
                        <td className="p-3 text-slate-500">{tx.transaction_used_for_betting ? 'Executed' : 'Attempted'}</td>
                        <td className="p-3">
                          {tx.transaction_used_for_betting 
                            ? <span className="bg-red-100 text-red-800 px-2 py-1 rounded text-xs font-bold">YES - VIOLATION</span> 
                            : <span className="text-amber-600 font-bold">Attempted / Unknown</span>}
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan={3} className="p-6 text-center text-slate-400 italic">No raw fiat transaction events recorded.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 3: Crypto Audit */}
          <TabsContent value="crypto" className="mt-3">
             <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-x-auto bg-white dark:bg-slate-900 max-h-[500px] overflow-y-auto shadow-xs">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800 border-b border-slate-200 dark:border-slate-700 text-slate-600 dark:text-slate-300 font-bold sticky top-0 z-10 shadow-2xs font-mono">
                  <tr>
                    <th className="p-3">Segment Index</th>
                    <th className="p-3">Crypto Context</th>
                    <th className="p-3">Betting Purpose</th>
                    <th className="p-3">AI Decision</th>
                    <th className="p-3">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800 font-mono">
                  {cryptoTx.length > 0 ? (
                    cryptoTx.map((tx: any, idx: number) => {
                      const isLinked = tx.decision === 'LINKED';
                      return (
                        <tr key={idx} className={isLinked ? 'bg-red-50 dark:bg-red-950/40' : ''}>
                          <td className="p-3 text-slate-700 dark:text-slate-300 font-bold">#{tx.segment_index}</td>
                          <td className="p-3 text-purple-600 font-bold">{tx.crypto_support?.toFixed(0)}%</td>
                          <td className="p-3 text-amber-600 font-bold">{tx.betting_purpose?.toFixed(0)}%</td>
                          <td className="p-3">
                            <span className={cn("px-2 py-1 rounded text-xs font-bold", isLinked ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-800")}>
                              {tx.decision}
                            </span>
                          </td>
                          <td className="p-3 text-slate-500 font-bold">{tx.confidence}%</td>
                        </tr>
                      );
                    })
                  ) : (
                    <tr>
                      <td colSpan={5} className="p-6 text-center text-slate-400 italic">No crypto transaction events recorded.</td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 4: Reports & Exports */}
          <TabsContent value="reports" className="mt-3">
            <Card className="border-slate-200 dark:border-slate-800 shadow-xs">
              <CardHeader className="pb-2">
                <CardTitle className="text-base font-bold flex items-center gap-2 text-slate-900 dark:text-slate-100 font-mono">
                  <Download className="w-4 h-4 text-blue-600" />
                  Download Complete Evidence Package
                </CardTitle>
                <p className="text-xs text-slate-500">
                  Export official assessment reports featuring AI screenshot summaries, segment timelines, and transaction attributions.
                </p>
              </CardHeader>
              <CardContent className="pt-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  <a
                    href={`/api/analyses/${activeTaskId}/export/docx`}
                    download={reportFileName("docx")}
                    onClick={() => handleExportFeedback("word")}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-blue-200 dark:border-blue-800 bg-blue-50/60 dark:bg-blue-950/40 hover:bg-blue-100/80 transition-all text-center group shadow-2xs"
                  >
                    <FileText className="w-8 h-8 text-blue-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-blue-900 dark:text-blue-200">Download Word (.docx)</span>
                    <span className="text-[10px] text-blue-600 dark:text-blue-400 mt-1 font-medium">Official Evidence Report</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/pdf`}
                    download={reportFileName("pdf")}
                    onClick={() => handleExportFeedback("pdf")}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-emerald-200 dark:border-emerald-800 bg-emerald-50/60 dark:bg-emerald-950/40 hover:bg-emerald-100/80 transition-all text-center group shadow-2xs"
                  >
                    <Download className="w-8 h-8 text-emerald-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-emerald-900 dark:text-emerald-200">Download PDF Report</span>
                    <span className="text-[10px] text-emerald-600 dark:text-emerald-400 mt-1 font-medium">Printable Brief</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/html`}
                    download={reportFileName("html")}
                    onClick={() => handleExportFeedback("html")}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-cyan-200 dark:border-cyan-800 bg-cyan-50/60 dark:bg-cyan-950/40 hover:bg-cyan-100/80 transition-all text-center group shadow-2xs"
                  >
                    <Download className="w-8 h-8 text-cyan-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-cyan-900 dark:text-cyan-200">Download HTML Report</span>
                    <span className="text-[10px] text-cyan-600 dark:text-cyan-400 mt-1 font-medium">Interactive Browser Report</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/json`}
                    download={reportFileName("json")}
                    onClick={() => handleExportFeedback("json")}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-purple-200 dark:border-purple-800 bg-purple-50/60 dark:bg-purple-950/40 hover:bg-purple-100/80 transition-all text-center group shadow-2xs"
                  >
                    <Download className="w-8 h-8 text-purple-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-purple-900 dark:text-purple-200">Export Raw JSON</span>
                    <span className="text-[10px] text-purple-600 dark:text-purple-400 mt-1 font-medium">Raw Machine Data</span>
                  </a>
                </div>

                <div className="mt-6 pt-4 border-t border-slate-100 dark:border-slate-800 flex justify-between items-center">
                  <span className="text-xs font-semibold text-slate-500">Need paper printouts or physical filing?</span>
                  <Button onClick={handlePrint} variant="outline" size="sm" className="text-xs h-8 font-bold flex gap-1.5">
                    <Printer className="w-3.5 h-3.5" /> Print Audit Report
                  </Button>
                </div>
              </CardContent>
            </Card>
          </TabsContent>
        </Tabs>
      </div>

    </div>
  );
}
