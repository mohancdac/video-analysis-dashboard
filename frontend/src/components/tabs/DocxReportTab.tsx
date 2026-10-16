"use client";

import { useEffect, useRef, useState } from "react";
import axios from "axios";
import { toast } from "sonner";
import {
  FileText,
  Download,
  Printer,
  RefreshCw,
  Maximize2,
  Minimize2,
  ZoomIn,
  ZoomOut,
  RotateCcw,
  ShieldCheck,
  ExternalLink,
  ChevronRight,
  BookOpen,
  Layers,
  Sparkles,
} from "lucide-react";
import { Button } from "@/components/ui/button";

export function DocxReportTab({
  taskId,
  summaryData,
}: {
  taskId: string | null;
  summaryData?: any;
}) {
  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || "227";
  const [isLoading, setIsLoading] = useState(true);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [zoomLevel, setZoomLevel] = useState(100);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [refreshKey, setRefreshKey] = useState(1);
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  const reportId = summaryData?.report_id || `Web-OGAI/2026/${activeTaskId}`;
  const reportFileName = (ext: string) =>
    reportId ? `${reportId.replace(/\//g, "_")}.${ext}` : `evidence_report_${activeTaskId}.${ext}`;

  const previewUrl = `/api/tasks/${activeTaskId}/report/docx-preview?k=${refreshKey}`;

  const handlePrint = () => {
    if (iframeRef.current && iframeRef.current.contentWindow) {
      try {
        iframeRef.current.contentWindow.focus();
        iframeRef.current.contentWindow.print();
      } catch (e) {
        toast.info("Opening system print dialog...");
        window.print();
      }
    } else {
      window.print();
    }
  };

  const handleRegenerate = async () => {
    setIsRegenerating(true);
    setIsLoading(true);
    toast.info("Regenerating official DOCX assessment report & PDF...");
    try {
      await axios.get(`/api/tasks/${activeTaskId}/report/docx-preview?regenerate=true`);
      setRefreshKey((k) => k + 1);
      toast.success("✔ DOCX report re-compiled successfully!");
    } catch (err: any) {
      toast.error(err.response?.data?.detail || "Failed to regenerate report");
    } finally {
      setIsRegenerating(false);
    }
  };

  const toggleFullscreen = () => {
    if (!isFullscreen) {
      if (containerRef.current?.requestFullscreen) {
        containerRef.current.requestFullscreen();
      }
      setIsFullscreen(true);
    } else {
      if (document.exitFullscreen) {
        document.exitFullscreen();
      }
      setIsFullscreen(false);
    }
  };

  useEffect(() => {
    const handleFsChange = () => {
      setIsFullscreen(!!document.fullscreenElement);
    };
    document.addEventListener("fullscreenchange", handleFsChange);
    return () => document.removeEventListener("fullscreenchange", handleFsChange);
  }, []);

  const scrollToSectionInIframe = (keyword: string) => {
    if (!iframeRef.current || !iframeRef.current.contentWindow) return;
    try {
      const doc = iframeRef.current.contentDocument || iframeRef.current.contentWindow.document;
      const elements = Array.from(doc.querySelectorAll("h1, h2, h3, p, b, u, font"));
      const match = elements.find((el) => el.textContent?.toLowerCase().includes(keyword.toLowerCase()));
      if (match) {
        match.scrollIntoView({ behavior: "smooth", block: "start" });
        toast.success(`Jumped to: ${keyword}`);
      } else {
        toast.info(`Section "${keyword}" is visible in document.`);
      }
    } catch {
      // Cross-origin fallback
    }
  };

  return (
    <div
      ref={containerRef}
      className={`space-y-4 font-['Inter'] ${
        isFullscreen ? "p-6 bg-slate-950 h-screen overflow-y-auto" : ""
      }`}
    >
      {/* Top Header Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 shadow-sm">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-blue-50 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800 flex items-center justify-center text-blue-600 dark:text-blue-400 shrink-0">
              <FileText className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2 flex-wrap">
                <h2 className="text-base font-bold text-slate-900 dark:text-white">
                  Technical Assessment Report (.docx)
                </h2>
                <span className="text-[11px] font-mono px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950/60 text-emerald-800 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 font-semibold flex items-center gap-1">
                  <ShieldCheck className="w-3 h-3 text-emerald-600" />
                  Section 69A IT Act Compliant
                </span>
                <span className="text-[11px] font-mono px-2.5 py-0.5 rounded-md bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 font-medium">
                  {reportId}
                </span>
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Full-fidelity preview of the official MeitY &amp; C-DAC court report layout, tables, logos, and evidence dossier before downloading.
              </p>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex flex-wrap items-center gap-2">
            <a
              href={`/api/analyses/${activeTaskId}/export/docx`}
              download={reportFileName("docx")}
              className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              title="Download editable Microsoft Word (.docx) file"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Word (.docx)</span>
            </a>

            <a
              href={`/api/analyses/${activeTaskId}/export/pdf`}
              download={reportFileName("pdf")}
              className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              title="Download court-ready immutable PDF dossier"
            >
              <Download className="w-3.5 h-3.5" />
              <span>PDF Report</span>
            </a>

            <Button
              onClick={handlePrint}
              variant="outline"
              size="sm"
              className="h-8.5 px-3 rounded-lg text-xs font-semibold text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 flex items-center gap-1.5 bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 cursor-pointer"
            >
              <Printer className="w-3.5 h-3.5" />
              <span>Print</span>
            </Button>

            <Button
              onClick={handleRegenerate}
              disabled={isRegenerating}
              variant="outline"
              size="sm"
              className="h-8.5 px-3 rounded-lg text-xs font-semibold text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 flex items-center gap-1.5 bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 cursor-pointer"
              title="Re-run python-docx generation with latest findings"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${isRegenerating ? "animate-spin text-blue-600" : ""}`} />
              <span>{isRegenerating ? "Rebuilding..." : "Regenerate"}</span>
            </Button>

            <Button
              onClick={toggleFullscreen}
              variant="outline"
              size="sm"
              className="h-8.5 px-2.5 rounded-lg text-xs text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 cursor-pointer"
              title={isFullscreen ? "Exit Fullscreen" : "Full Screen Preview"}
            >
              {isFullscreen ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
            </Button>
          </div>
        </div>

        {/* Quick Navigation Jump-Bar */}
        <div className="mt-3 pt-3 border-t border-slate-100 dark:border-slate-800 flex flex-wrap items-center justify-between gap-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5 text-slate-600 dark:text-slate-300">
            <span className="font-semibold text-slate-400 text-[11px] uppercase tracking-wider mr-1">
              Jump To Section:
            </span>
            <button
              onClick={() => scrollToSectionInIframe("TECHNICAL ASSESSMENT REPORT")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              Cover Page
            </button>
            <button
              onClick={() => scrollToSectionInIframe("TABLE OF CONTENTS")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              Table of Contents
            </button>
            <button
              onClick={() => scrollToSectionInIframe("1. Executive summary")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              1. Executive Summary
            </button>
            <button
              onClick={() => scrollToSectionInIframe("2. Brief description")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              2. Brief Description
            </button>
            <button
              onClick={() => scrollToSectionInIframe("3. Observations")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              3. Observations
            </button>
            <button
              onClick={() => scrollToSectionInIframe("4. Screenshots")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
            >
              4. Screenshots &amp; QR
            </button>
            <button
              onClick={() => scrollToSectionInIframe("Annexure - I")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 hover:bg-blue-100 text-[11px] font-medium transition cursor-pointer"
            >
              Annexure I (Emergency Blocking)
            </button>
            <button
              onClick={() => scrollToSectionInIframe("Annexure - II")}
              className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 hover:bg-blue-100 text-[11px] font-medium transition cursor-pointer"
            >
              Annexure II (Review Meeting)
            </button>
          </div>

          {/* Zoom Controls */}
          <div className="flex items-center gap-1">
            <span className="text-[11px] text-slate-400 font-mono mr-1">Zoom:</span>
            <button
              onClick={() => setZoomLevel((z) => Math.max(60, z - 10))}
              className="p-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300"
              title="Zoom Out"
            >
              <ZoomOut className="w-3 h-3" />
            </button>
            <span className="text-[11px] font-mono font-semibold w-10 text-center text-slate-700 dark:text-slate-300">
              {zoomLevel}%
            </span>
            <button
              onClick={() => setZoomLevel((z) => Math.min(150, z + 10))}
              className="p-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300"
              title="Zoom In"
            >
              <ZoomIn className="w-3 h-3" />
            </button>
            <button
              onClick={() => setZoomLevel(100)}
              className="p-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300 ml-0.5"
              title="Reset Zoom to 100%"
            >
              <RotateCcw className="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      {/* Main Document Viewer Frame */}
      <div className="relative rounded-xl border border-slate-300 dark:border-slate-800 bg-slate-900 overflow-hidden shadow-lg min-h-[780px]">
        {/* Loading Overlay */}
        {isLoading && (
          <div className="absolute inset-0 z-20 flex flex-col items-center justify-center bg-slate-900/90 backdrop-blur-xs text-white">
            <RefreshCw className="w-8 h-8 animate-spin text-blue-500 mb-3" />
            <div className="text-sm font-semibold tracking-wide">Rendering DOCX Document Preview...</div>
            <div className="text-xs text-slate-400 mt-1">
              Formatting official MeitY / C-DAC paper sheets, tables, and forensic annexures
            </div>
          </div>
        )}

        {/* Embedded Document Frame */}
        <div
          className="w-full flex justify-center overflow-auto p-4 transition-transform duration-150"
          style={{ minHeight: isFullscreen ? "calc(100vh - 180px)" : "850px" }}
        >
          <iframe
            ref={iframeRef}
            src={previewUrl}
            key={refreshKey}
            onLoad={() => setIsLoading(false)}
            title="Court Report DOCX Preview"
            className="border-none w-full shadow-2xl rounded-sm transition-all"
            style={{
              minHeight: isFullscreen ? "calc(100vh - 200px)" : "840px",
              maxWidth: "100%",
              transform: zoomLevel !== 100 ? `scale(${zoomLevel / 100})` : undefined,
              transformOrigin: "top center",
            }}
          />
        </div>
      </div>

      {/* Document Information Footer */}
      <div className="flex flex-wrap items-center justify-between text-xs text-slate-500 dark:text-slate-400 px-2 py-1">
        <div className="flex items-center gap-2">
          <span>Official MeitY Template format</span>
          <span>·</span>
          <span>Self-contained with embedded screenshot evidence</span>
          <span>·</span>
          <span>Includes Annexures I &amp; II</span>
        </div>
        <div>
          <span>Tip: Use Ctrl+P or the Print button to print this document directly.</span>
        </div>
      </div>
    </div>
  );
}
