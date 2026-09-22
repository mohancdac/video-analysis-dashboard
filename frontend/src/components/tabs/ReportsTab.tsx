import { useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import { Download, Printer, AlertTriangle, CheckCircle, ShieldAlert, FileText, ArrowRight, Table, Shield, RefreshCw, Code } from "lucide-react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

export function ReportsTab({ summaryData, taskId }: { summaryData: any; taskId?: string }) {
  if (!summaryData) return null;

  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || summaryData?.metadata?.task_id || "227";
  const [isDispatching, setIsDispatching] = useState(false);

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
  const bankingSegs = verdicts.filter((s: any) => (s.banking_context || 0) > 50);

  const hasBetting = betScores.some((s: number) => s > 50);
  const hasTransactions = betTx.length > 0 || cryptoTx.length > 0;
  
  let verdictStatus = "PASS";
  let verdictTitle = "LOW RISK - No Major Violations Detected";
  let verdictColor = "bg-[#D1FAE5] text-[#064E3B] border-[#A7F3D0]";
  let VerdictIcon = CheckCircle;

  if (hasBetting && hasTransactions) {
    verdictStatus = "FAIL";
    verdictTitle = "CRITICAL RISK - Illegal Betting Application with Active Transactions Detected";
    verdictColor = "bg-[#FEE2E2] text-[#7F1D1D] border-[#FECACA]";
    VerdictIcon = ShieldAlert;
  } else if (hasBetting || hasTransactions || qrSegments.length > 0) {
    verdictStatus = "WARNING";
    verdictTitle = "MEDIUM RISK - Suspicious Keywords or Payment Mechanisms Found";
    verdictColor = "bg-[#FFF7ED] text-[#7C2D12] border-[#FED7AA]";
    VerdictIcon = AlertTriangle;
  }

  // Key Evidence Table items
  const keyEvidence = verdicts.filter((s: any) => 
    (s.betting_score || 0) > 50 || (s.transaction_likely || 0) > 50 || s.qr_detected || (s.transaction_executed || 0) > 0
  ).sort((a: any, b: any) => (b.transaction_likely || 0) - (a.transaction_likely || 0)).slice(0, 10);

  return (
    <div className="space-y-6 font-['Inter'] print:bg-white print:p-8" id="report-content">
      
      {/* Top Action Bar (Hidden in Print) */}
      <div className="flex flex-wrap justify-end gap-2.5 print:hidden">
        <a
          href={`/api/analyses/${activeTaskId}/export/docx`}
          download={`evidence_report_task_${activeTaskId}.docx`}
          className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-4 py-2 rounded-lg flex items-center gap-2 transition-colors shadow-sm"
        >
          <FileText size={15} /> 📝 Download Word (.docx) Report
        </a>
        <a
          href={`/api/analyses/${activeTaskId}/export/pdf`}
          download={`evidence_report_task_${activeTaskId}.pdf`}
          className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-4 py-2 rounded-lg flex items-center gap-2 transition-colors shadow-sm"
        >
          <Download size={15} /> Download PDF Report
        </a>
        <a
          href={`/api/analyses/${activeTaskId}/export/html`}
          download={`evidence_report_task_${activeTaskId}.html`}
          className="bg-cyan-600 hover:bg-cyan-700 text-white font-bold text-xs px-4 py-2 rounded-lg flex items-center gap-2 transition-colors shadow-sm"
        >
          <Download size={15} /> View HTML Report
        </a>
        <a
          href={`/api/analyses/${activeTaskId}/export/json`}
          download={`evidence_report_task_${activeTaskId}.json`}
          className="bg-purple-600 hover:bg-purple-700 text-white font-bold text-xs px-4 py-2 rounded-lg flex items-center gap-2 transition-colors shadow-sm"
        >
          <Code size={15} /> JSON Data
        </a>
        <Button
          onClick={handleDispatch}
          disabled={isDispatching}
          className="bg-orange-600 hover:bg-orange-700 text-white h-9 px-4 rounded-lg text-xs font-bold flex gap-2 shadow-sm"
        >
          <RefreshCw size={15} className={isDispatching ? "animate-spin" : ""} /> 🔄 Dispatch to OG-PRATS
        </Button>
        <Button onClick={handlePrint} className="bg-slate-800 text-white hover:bg-slate-700 h-9 px-4 rounded-lg text-xs font-bold flex gap-2">
          <Printer size={15} /> Print Audit Report
        </Button>
      </div>

      {/* 1. Final Verdict Banner (Matching Streamlit Screenshot) */}
      <div className={cn("p-6 rounded-xl border-2 flex items-start gap-4 shadow-sm", verdictColor)}>
        <VerdictIcon className="w-8 h-8 shrink-0 mt-0.5" />
        <div>
          <div className="text-xs font-extrabold uppercase tracking-widest opacity-80 mb-1">
            FINAL COMPLIANCE VERDICT: {verdictStatus}
          </div>
          <h2 className="text-xl font-black">{verdictTitle}</h2>
          <div className="mt-2 text-xs font-semibold opacity-90">
            Analysis analyzed {verdicts.length} video segments. Found {qrSegments.length} QR codes, {betTx.length} fiat transaction attempts, and {cryptoTx.length} crypto transaction attempts.
          </div>
        </div>
      </div>

      {/* 2. Key Evidence Findings + Attributed Transaction Flows (2 columns) */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        
        {/* Left Column: Key Evidence Findings */}
        <div>
          <div className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-2 flex items-center gap-2">
            KEY EVIDENCE FINDINGS
          </div>
          <div className="border border-slate-200 rounded-xl overflow-hidden bg-white shadow-sm">
            {keyEvidence.length > 0 ? (
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-bold">
                  <tr>
                    <th className="p-3">Time</th>
                    <th className="p-3">Violation Signal</th>
                    <th className="p-3">Score</th>
                    <th className="p-3">Extracted OCR Proof</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-['JetBrains_Mono']">
                  {keyEvidence.map((seg: any, idx: number) => {
                    let signal = "Suspicious Activity";
                    if ((seg.transaction_executed || 0) > 50) signal = "Transaction Executed";
                    else if (seg.qr_detected) signal = "QR Payment Code";
                    else if ((seg.transaction_likely || 0) > 50) signal = "Transaction Context";
                    else if ((seg.betting_score || 0) > 50) signal = "Betting UI";
                    
                    const score = Math.max(seg.transaction_executed || 0, seg.transaction_likely || 0, seg.betting_score || 0);
                    
                    return (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="p-3 text-slate-500 whitespace-nowrap">{seg.start_time?.toFixed(1)}s - {seg.end_time?.toFixed(1)}s</td>
                        <td className="p-3 font-semibold text-slate-900">{signal}</td>
                        <td className="p-3 text-red-600 font-bold">{score.toFixed(0)}%</td>
                        <td className="p-3 text-slate-400 max-w-[200px] truncate" title={seg.ocr_text}>{seg.ocr_text || "No text"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <div className="p-6 text-center text-slate-400 font-mono text-xs">No significant violations found in segments.</div>
            )}
          </div>
        </div>

        {/* Right Column: Attributed Transaction Flows */}
        <div>
          <div className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-2 flex items-center gap-2">
            ATTRIBUTED TRANSACTION FLOWS
          </div>
          
          <div className="space-y-4">
            <Card className="border-slate-200 shadow-sm">
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-bold text-slate-600 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-slate-400" /> Fiat Payment Flow
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-0">
                {betTx.length > 0 ? (
                  <div className="space-y-3 mt-2">
                    {betTx.map((tx: any, i: number) => (
                      <div key={i} className="flex items-center gap-2 p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs">
                        <div className="text-center p-1.5 bg-white rounded border border-slate-200 shadow-sm shrink-0">
                          <div className="text-[9px] font-bold text-slate-400">BETTING UI</div>
                          <div className="font-mono text-xs font-bold text-amber-600">Detected</div>
                        </div>
                        <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        <div className="text-center p-1.5 bg-white rounded border border-slate-200 shadow-sm shrink-0">
                          <div className="text-[9px] font-bold text-slate-400">QR / INTENT</div>
                          <div className="font-mono text-xs font-bold text-cyan-600">Scanned</div>
                        </div>
                        <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                        <div className="text-center p-1.5 bg-red-50 rounded border border-red-200 shadow-sm flex-1">
                          <div className="text-[9px] font-bold text-red-800">TRANSACTION ATTEMPT</div>
                          <div className="font-mono text-xs font-bold text-red-700">{tx.transaction_time}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="text-slate-400 italic text-xs py-3">No fiat transactions attributed.</div>
                )}
              </CardContent>
            </Card>

            <Card className="border-slate-200 shadow-sm">
              <CardHeader className="pb-2">
                <CardTitle className="text-xs font-bold text-slate-600 flex items-center gap-2">
                  <FileText className="w-4 h-4 text-slate-400" /> Crypto Flow
                </CardTitle>
              </CardHeader>
              <CardContent className="pt-0">
                {cryptoTx.length > 0 ? (
                  <div className="space-y-3 mt-2">
                    {cryptoTx.map((tx: any, i: number) => {
                      const isLinked = tx.decision === 'LINKED';
                      return (
                        <div key={i} className="flex items-center gap-2 p-2.5 bg-slate-50 rounded-lg border border-slate-200 text-xs">
                          <div className="text-center p-1.5 bg-white rounded border border-slate-200 shadow-sm shrink-0">
                            <div className="text-[9px] font-bold text-slate-400">CRYPTO CONTEXT</div>
                            <div className="font-mono text-xs font-bold text-purple-600">Score: {tx.crypto_support?.toFixed(0)}</div>
                          </div>
                          <ArrowRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                          <div className={cn("text-center p-1.5 rounded border shadow-sm flex-1", isLinked ? "bg-red-50 border-red-200" : "bg-amber-50 border-amber-200")}>
                            <div className={cn("text-[9px] font-bold", isLinked ? "text-red-800" : "text-amber-800")}>VERDICT: {tx.decision}</div>
                            <div className={cn("font-mono text-xs font-bold", isLinked ? "text-red-700" : "text-amber-700")}>Conf: {tx.confidence}%</div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <div className="text-slate-400 italic text-xs py-3">No crypto transactions attributed.</div>
                )}
              </CardContent>
            </Card>
          </div>
        </div>
      </div>

      {/* 3. Raw Data Audit Logs (Matching Streamlit 4-tab section) */}
      <div className="print:hidden">
        <div className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3 flex items-center gap-2">
          <Table className="w-4 h-4 text-slate-400" /> RAW DATA AUDIT LOGS
        </div>

        <Tabs defaultValue="ledger" className="w-full">
          <TabsList className="grid grid-cols-4 bg-slate-100 p-1 rounded-xl">
            <TabsTrigger value="ledger" className="text-xs font-bold data-[state=active]:bg-white rounded-lg">Segment Ledger</TabsTrigger>
            <TabsTrigger value="fiat" className="text-xs font-bold data-[state=active]:bg-white rounded-lg">Fiat Audit</TabsTrigger>
            <TabsTrigger value="crypto" className="text-xs font-bold data-[state=active]:bg-white rounded-lg">Crypto Audit</TabsTrigger>
            <TabsTrigger value="reports" className="text-xs font-bold data-[state=active]:bg-white rounded-lg">Forensic Reports & Exports</TabsTrigger>
          </TabsList>

          {/* TAB 1: Segment Ledger */}
          <TabsContent value="ledger" className="mt-4">
            <div className="border border-slate-200 rounded-xl overflow-x-auto bg-white max-h-[500px] overflow-y-auto shadow-sm">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-bold sticky top-0 z-10 shadow-sm">
                  <tr>
                    <th className="p-3 whitespace-nowrap">Seg # (Time)</th>
                    <th className="p-3">OCR Snippet</th>
                    <th className="p-3 text-center">Bank %</th>
                    <th className="p-3 text-center">Crypto %</th>
                    <th className="p-3 text-center">Tx Likely %</th>
                    <th className="p-3 text-center">Tx Exec %</th>
                    <th className="p-3 text-center">Bet Score</th>
                    <th className="p-3 text-center">QR?</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {verdicts.map((seg: any, idx: number) => {
                    const bScore = betScores[idx] || 0;
                    return (
                      <tr key={idx} className="hover:bg-slate-50">
                        <td className="p-3 text-slate-500 whitespace-nowrap">
                          <span className="font-bold text-slate-700">#{seg.segment_index}</span> <br/>
                          {seg.start_time?.toFixed(1)}s - {seg.end_time?.toFixed(1)}s
                        </td>
                        <td className="p-3 text-slate-500 max-w-[200px] truncate" title={seg.ocr_text}>{seg.ocr_text || "-"}</td>
                        <td className={`p-3 text-center ${seg.banking_context > 50 ? 'text-[#0891B2] font-bold bg-cyan-50' : 'text-slate-400'}`}>{seg.banking_context || 0}%</td>
                        <td className={`p-3 text-center ${seg.crypto_context > 50 ? 'text-[#7C3AED] font-bold bg-purple-50' : 'text-slate-400'}`}>{seg.crypto_context || 0}%</td>
                        <td className={`p-3 text-center ${seg.transaction_likely > 50 ? 'text-[#DC2626] font-bold bg-red-50' : 'text-slate-400'}`}>{seg.transaction_likely || 0}%</td>
                        <td className={`p-3 text-center ${seg.transaction_executed > 50 ? 'text-[#059669] font-bold bg-emerald-50' : 'text-slate-400'}`}>{seg.transaction_executed || 0}%</td>
                        <td className={`p-3 text-center ${bScore > 50 ? 'text-[#D97706] font-bold bg-amber-50' : 'text-slate-400'}`}>{bScore}%</td>
                        <td className="p-3 text-center">{seg.qr_detected ? <span className="bg-[#FEF3C7] text-[#92400E] px-2 py-1 rounded text-[10px] font-bold">YES</span> : <span className="text-slate-300">-</span>}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 2: Fiat Audit */}
          <TabsContent value="fiat" className="mt-4">
             <div className="border border-slate-200 rounded-xl overflow-x-auto bg-white max-h-[500px] overflow-y-auto shadow-sm">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-bold sticky top-0 z-10 shadow-sm">
                  <tr>
                    <th className="p-3">Time Window</th>
                    <th className="p-3">Status</th>
                    <th className="p-3">Linked to Betting?</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {betTx.length > 0 ? (
                    betTx.map((tx: any, idx: number) => (
                      <tr key={idx} className={tx.transaction_used_for_betting ? 'bg-red-50' : ''}>
                        <td className="p-3 text-slate-700 font-bold">{tx.transaction_time}</td>
                        <td className="p-3 text-slate-500">{tx.transaction_used_for_betting ? 'Executed' : 'Attempted'}</td>
                        <td className="p-3">
                          {tx.transaction_used_for_betting 
                            ? <span className="bg-red-100 text-red-800 px-2 py-1 rounded text-xs font-bold">YES - VIOLATION</span> 
                            : <span className="text-amber-600 font-bold">Attempted / Unknown</span>}
                        </td>
                      </tr>
                    ))
                  ) : <tr><td colSpan={3} className="p-6 text-center text-slate-400 italic">No fiat transactions recorded.</td></tr>}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 3: Crypto Audit */}
          <TabsContent value="crypto" className="mt-4">
             <div className="border border-slate-200 rounded-xl overflow-x-auto bg-white max-h-[500px] overflow-y-auto shadow-sm">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 font-bold sticky top-0 z-10 shadow-sm">
                  <tr>
                    <th className="p-3">Segment Index</th>
                    <th className="p-3">Crypto Support</th>
                    <th className="p-3">Betting Purpose</th>
                    <th className="p-3">AI Decision</th>
                    <th className="p-3">Confidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {cryptoTx.length > 0 ? (
                    cryptoTx.map((tx: any, idx: number) => {
                      const isLinked = tx.decision === 'LINKED';
                      return (
                        <tr key={idx} className={isLinked ? 'bg-red-50' : ''}>
                          <td className="p-3 text-slate-700 font-bold">#{tx.segment_index}</td>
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
                  ) : <tr><td colSpan={5} className="p-6 text-center text-slate-400 italic">No crypto transactions recorded.</td></tr>}
                </tbody>
              </table>
            </div>
          </TabsContent>

          {/* TAB 4: Forensic Reports & Exports */}
          <TabsContent value="reports" className="mt-4">
            <Card className="border-slate-200 shadow-sm">
              <CardHeader className="pb-2">
                <CardTitle className="text-base font-bold flex items-center gap-2 text-slate-900">
                  📥 Download Complete Evidence Package
                </CardTitle>
                <p className="text-xs text-slate-500">
                  Export court-admissible reports featuring AI screenshot summaries, segment timelines, and transaction attributions.
                </p>
              </CardHeader>
              <CardContent className="pt-4">
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                  <a
                    href={`/api/analyses/${activeTaskId}/export/docx`}
                    download={`evidence_report_task_${activeTaskId}.docx`}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-blue-200 bg-blue-50/60 hover:bg-blue-100/80 transition-all text-center group shadow-xs"
                  >
                    <FileText className="w-8 h-8 text-blue-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-blue-900">Download Word (.docx)</span>
                    <span className="text-[10px] text-blue-600 mt-1 font-medium">Official Evidence Report</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/pdf`}
                    download={`evidence_report_task_${activeTaskId}.pdf`}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-emerald-200 bg-emerald-50/60 hover:bg-emerald-100/80 transition-all text-center group shadow-xs"
                  >
                    <Download className="w-8 h-8 text-emerald-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-emerald-900">Download PDF Report</span>
                    <span className="text-[10px] text-emerald-600 mt-1 font-medium">Printable Forensic Brief</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/html`}
                    download={`evidence_report_task_${activeTaskId}.html`}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-cyan-200 bg-cyan-50/60 hover:bg-cyan-100/80 transition-all text-center group shadow-xs"
                  >
                    <Download className="w-8 h-8 text-cyan-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-cyan-900">Download HTML Report</span>
                    <span className="text-[10px] text-cyan-600 mt-1 font-medium">Interactive Browser Report</span>
                  </a>

                  <a
                    href={`/api/analyses/${activeTaskId}/export/json`}
                    download={`evidence_report_task_${activeTaskId}.json`}
                    className="flex flex-col items-center justify-center p-4 rounded-xl border border-purple-200 bg-purple-50/60 hover:bg-purple-100/80 transition-all text-center group shadow-xs"
                  >
                    <Download className="w-8 h-8 text-purple-600 mb-2 group-hover:scale-110 transition-transform" />
                    <span className="text-xs font-extrabold text-purple-900">Export Raw JSON</span>
                    <span className="text-[10px] text-purple-600 mt-1 font-medium">Raw Forensic Machine Data</span>
                  </a>
                </div>

                <div className="mt-6 pt-4 border-t border-slate-100 flex justify-between items-center">
                  <span className="text-xs font-semibold text-slate-500">Need paper printouts or physical filing?</span>
                  <Button onClick={handlePrint} variant="outline" className="text-xs h-9 font-bold flex gap-2">
                    <Printer className="w-4 h-4" /> Print Audit Report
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
