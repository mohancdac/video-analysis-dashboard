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
  Eye,
  FileCheck2,
  CheckCircle2,
  PanelLeftClose,
  PanelLeftOpen,
  User,
  Workflow,
} from "lucide-react";
import { Button } from "@/components/ui/button";

interface DocxPageLink {
  kind: "internal" | "external";
  target_page?: number;
  target_section?: string;
  url?: string;
  label?: string;
  tooltip?: string;
  left_pct: number;
  top_pct: number;
  width_pct: number;
  height_pct: number;
}

interface DocxPage {
  page_number: number;
  filename: string;
  url: string;
  title: string;
  links?: DocxPageLink[];
}

interface DocxSection {
  name: string;
  page: number;
}

interface DocxManifest {
  task_id: string;
  report_id?: string;
  investigator_name?: string;
  investigator_username?: string;
  total_pages: number;
  pdf_filename: string;
  docx_filename: string;
  pages: DocxPage[];
  sections: DocxSection[];
}

export function DocxReportTab({
  taskId,
  summaryData,
}: {
  taskId: string | null;
  summaryData?: any;
}) {
  const activeTaskId = taskId || summaryData?.task_id || summaryData?.id || "227";
  const [manifest, setManifest] = useState<DocxManifest | null>(null);
  const [cacheBuster, setCacheBuster] = useState<number>(() => Date.now());
  const [isLoading, setIsLoading] = useState(true);
  const [isRegenerating, setIsRegenerating] = useState(false);
  const [viewMode, setViewMode] = useState<"pages" | "pdf">("pages");
  const [zoomLevel, setZoomLevel] = useState(100);
  const [showThumbnails, setShowThumbnails] = useState(true);
  const [activePage, setActivePage] = useState(1);
  const [highlightedPage, setHighlightedPage] = useState<number | null>(null);
  const [hoveredLink, setHoveredLink] = useState<{ pageNum: number; idx: number; link: DocxPageLink } | null>(null);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);
  const scrollContainerRef = useRef<HTMLDivElement>(null);

  const getPageUrl = (url: string) => {
    if (!url) return "";
    const sep = url.includes("?") ? "&" : "?";
    return `${url}${sep}_cb=${cacheBuster}`;
  };

  const reportId =
    manifest?.report_id ||
    summaryData?.report_id ||
    `Web-OGAI/2026/${activeTaskId}`;

  const reportFileName = (ext: string) =>
    reportId ? `${reportId.replace(/\//g, "_")}.${ext}` : `evidence_report_${activeTaskId}.${ext}`;

  // Fetch document manifest
  const fetchManifest = async (force: boolean = false) => {
    try {
      if (force) {
        setIsRegenerating(true);
      } else {
        setIsLoading(true);
      }

      const res = await axios.get<DocxManifest>(
        `/api/tasks/${activeTaskId}/report/docx-manifest${force ? "?regenerate=true" : ""}`
      );
      setManifest(res.data);
      setCacheBuster(Date.now());
      if (force) {
        toast.success("✔ Assessment report & pages regenerated successfully!");
      }
    } catch (err: any) {
      console.error("Failed to load docx manifest:", err);
      toast.error(err.response?.data?.detail || "Failed to load document pages");
    } finally {
      setIsLoading(false);
      setIsRegenerating(false);
    }
  };

  useEffect(() => {
    if (activeTaskId) {
      fetchManifest(false);
    }
  }, [activeTaskId]);

  // Jump to specific page
  const jumpToPage = (pageNum: number) => {
    setActivePage(pageNum);
    setHoveredLink(null);
    setHighlightedPage(pageNum);
    setTimeout(() => {
      setHighlightedPage((cur) => (cur === pageNum ? null : cur));
    }, 1600);
    const targetEl = document.getElementById(`docx-page-${pageNum}`);
    if (targetEl) {
      targetEl.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  };

  // Scroll listener to update active page indicator
  useEffect(() => {
    const handleScroll = () => {
      if (!scrollContainerRef.current || !manifest?.pages?.length) return;
      const pages = manifest.pages;
      for (const p of pages) {
        const el = document.getElementById(`docx-page-${p.page_number}`);
        if (el) {
          const rect = el.getBoundingClientRect();
          if (rect.top <= 200 && rect.bottom >= 200) {
            setActivePage(p.page_number);
            break;
          }
        }
      }
    };

    const scroller = scrollContainerRef.current;
    if (scroller) {
      scroller.addEventListener("scroll", handleScroll, { passive: true });
      return () => scroller.removeEventListener("scroll", handleScroll);
    }
  }, [manifest]);

  const handlePrint = () => {
    if (viewMode === "pdf") {
      window.print();
    } else {
      // Direct print of current page view
      window.print();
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

  // Compute container width based on zoom level
  const baseWidthPx = 860;
  const currentWidthPx = Math.round((baseWidthPx * zoomLevel) / 100);

  return (
    <div
      ref={containerRef}
      className={`space-y-3 font-['Inter'] ${
        isFullscreen ? "p-4 bg-slate-950 h-screen overflow-hidden flex flex-col" : ""
      }`}
    >
      {/* Top Header Card */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl p-4 shadow-sm shrink-0">
        <div className="flex flex-wrap items-center justify-between gap-3">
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
                <span className="text-[11px] font-sans px-2.5 py-0.5 rounded-md bg-blue-50 dark:bg-blue-950/60 text-blue-800 dark:text-blue-300 border border-blue-200 dark:border-blue-800 font-semibold flex items-center gap-1.5 shadow-2xs">
                  <User className="w-3 h-3 text-blue-600 dark:text-blue-400" />
                  <span>Investigator: <strong className="text-slate-900 dark:text-white font-bold">{manifest?.investigator_name || summaryData?.investigator_name || "Satyam"}</strong></span>
                </span>
                {manifest && (
                  <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-800 font-medium">
                    {manifest.total_pages} Pages (A4)
                  </span>
                )}
              </div>
              <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
                Exact 1:1 assessment report preview with standardized running headers, confidential markings, dot-leader table of contents, and annexures.
              </p>
            </div>
          </div>

          {/* Action Buttons */}
          <div className="flex flex-wrap items-center gap-2">
            {/* View Mode Toggle */}
            <div className="flex items-center bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700 mr-1">
              <button
                onClick={() => setViewMode("pages")}
                className={`px-2.5 py-1 text-xs font-semibold rounded-md transition-all flex items-center gap-1.5 cursor-pointer ${
                  viewMode === "pages"
                    ? "bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900"
                }`}
                title="View authentic A4 paper sheets with page-by-page layout"
              >
                <Layers className="w-3.5 h-3.5" />
                <span>A4 Sheets</span>
              </button>
              <button
                onClick={() => setViewMode("pdf")}
                className={`px-2.5 py-1 text-xs font-semibold rounded-md transition-all flex items-center gap-1.5 cursor-pointer ${
                  viewMode === "pdf"
                    ? "bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-xs"
                    : "text-slate-600 dark:text-slate-400 hover:text-slate-900"
                }`}
                title="View inside embedded browser PDF viewer"
              >
                <BookOpen className="w-3.5 h-3.5" />
                <span>PDF Engine</span>
              </button>
            </div>

            <a
              href={`/api/analyses/${activeTaskId}/export/docx`}
              download={reportFileName("docx")}
              className="bg-blue-600 hover:bg-blue-700 text-white font-bold text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              title="Download editable Microsoft Word (.docx) assessment document"
            >
              <FileText className="w-3.5 h-3.5" />
              <span>Word (.docx)</span>
            </a>

            <a
              href={`/api/tasks/${activeTaskId}/report/docx-pdf?download=true`}
              download={reportFileName("pdf")}
              className="bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              title="Download official Assessment Report PDF"
            >
              <Download className="w-3.5 h-3.5" />
              <span>PDF Report</span>
            </a>

            <a
              href={`/outputs/${activeTaskId}/workflow_diagram.png`}
              target="_blank"
              rel="noreferrer"
              className="bg-purple-600 hover:bg-purple-700 text-white font-bold text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 transition-colors shadow-xs"
              title="View full-resolution 300 DPI Workflow Architecture Diagram (ANN-07)"
            >
              <Workflow className="w-3.5 h-3.5" />
              <span>Flowchart (ANN-07)</span>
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
              onClick={() => fetchManifest(true)}
              disabled={isRegenerating}
              variant="outline"
              size="sm"
              className="h-8.5 px-3 rounded-lg text-xs font-semibold text-slate-700 dark:text-slate-200 border-slate-200 dark:border-slate-700 flex items-center gap-1.5 bg-white dark:bg-slate-800 hover:bg-slate-50 dark:hover:bg-slate-700 cursor-pointer"
              title="Re-run python-docx generation with latest findings and re-render pages"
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
            {viewMode === "pages" && (
              <button
                onClick={() => setShowThumbnails(!showThumbnails)}
                className={`p-1 px-2 rounded border text-[11px] font-semibold flex items-center gap-1 transition cursor-pointer mr-1 ${
                  showThumbnails
                    ? "bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 border-blue-300 dark:border-blue-800"
                    : "bg-slate-50 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700 hover:bg-slate-100"
                }`}
                title={showThumbnails ? "Hide Thumbnail Sidebar" : "Show Thumbnail Sidebar"}
              >
                {showThumbnails ? <PanelLeftClose className="w-3 h-3" /> : <PanelLeftOpen className="w-3 h-3" />}
                <span>Thumbnails</span>
              </button>
            )}

            <span className="font-semibold text-slate-400 text-[11px] uppercase tracking-wider mr-1">
              Jump To Section:
            </span>

            {manifest?.sections && manifest.sections.length > 0 ? (
              manifest.sections.map((sec, idx) => (
                <button
                  key={idx}
                  onClick={() => jumpToPage(sec.page)}
                  className={`px-2 py-0.5 rounded border text-[11px] font-medium transition cursor-pointer ${
                    activePage === sec.page
                      ? "bg-blue-600 text-white border-blue-600"
                      : sec.name.includes("Annexure")
                      ? "border-blue-200 dark:border-blue-800 bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 hover:bg-blue-100"
                      : "border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-slate-700 dark:text-slate-200"
                  }`}
                >
                  {sec.name
                    .replace(/3\.1\s*(Syndicate\s*&\s*Similarity|Syndicate Infrastructure\s*&\s*Similarity Analysis)/i, "3.1 Similarity Analysis")
                    .replace(/3\.2\s*(Cashier\s*&\s*Payment Intel|Cashier Flow\s*&\s*Payment Account Intelligence)/i, "3.2 Payment Account Details")
                    .replace(/Mule Intel/i, "Payment Account Details")
                    .replace(/Mule/i, "Payment")}
                </button>
              ))
            ) : (
              <>
                <button
                  onClick={() => jumpToPage(1)}
                  className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
                >
                  Cover Page
                </button>
                <button
                  onClick={() => jumpToPage(2)}
                  className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
                >
                  Table of Contents
                </button>
                <button
                  onClick={() => jumpToPage(3)}
                  className="px-2 py-0.5 rounded border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800 hover:bg-slate-100 text-[11px] font-medium transition cursor-pointer"
                >
                  1. Executive Summary
                </button>
              </>
            )}
          </div>

          {/* Zoom Controls */}
          {viewMode === "pages" && (
            <div className="flex items-center gap-1">
              <span className="text-[11px] text-slate-400 font-mono mr-1">Zoom:</span>
              <button
                onClick={() => setZoomLevel((z) => Math.max(60, z - 10))}
                className="p-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300 cursor-pointer"
                title="Zoom Out"
              >
                <ZoomOut className="w-3 h-3" />
              </button>
              <span className="text-[11px] font-mono font-semibold w-11 text-center text-slate-700 dark:text-slate-300">
                {zoomLevel}%
              </span>
              <button
                onClick={() => setZoomLevel((z) => Math.min(150, z + 10))}
                className="p-1 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300 cursor-pointer"
                title="Zoom In"
              >
                <ZoomIn className="w-3 h-3" />
              </button>
              <button
                onClick={() => setZoomLevel(100)}
                className="p-1 px-1.5 rounded border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-800 hover:bg-slate-100 text-slate-600 dark:text-slate-300 text-[11px] font-medium cursor-pointer"
                title="Reset Zoom to 100%"
              >
                <RotateCcw className="w-3 h-3" />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Main Document Viewer Stage */}
      <div
        className={`relative rounded-xl border border-slate-800 bg-[#090d16] overflow-hidden shadow-2xl flex ${
          isFullscreen ? "flex-1 min-h-0" : "min-h-[780px] h-[calc(100vh-230px)]"
        }`}
      >
        {/* Loading Overlay */}
        {(isLoading || isRegenerating) && (
          <div className="absolute inset-0 z-30 flex flex-col items-center justify-center bg-slate-950/85 backdrop-blur-xs text-white">
            <RefreshCw className="w-8 h-8 animate-spin text-blue-500 mb-3" />
            <div className="text-sm font-semibold tracking-wide">
              {isRegenerating ? "Re-Compiling Official Report & Pages..." : "Loading Official A4 Document Pages..."}
            </div>
            <div className="text-xs text-slate-400 mt-1">
              Rendering standardized paper sheets, tables, and annexures
            </div>
          </div>
        )}

        {/* Thumbnail Sidebar (collapsible) */}
        {viewMode === "pages" && showThumbnails && manifest?.pages && (
          <div className="w-48 bg-slate-950/90 border-r border-slate-800 flex flex-col shrink-0 overflow-hidden">
            <div className="p-2.5 border-b border-slate-800/80 flex items-center justify-between text-xs text-slate-400 font-semibold tracking-wide uppercase">
              <span>Pages ({manifest.total_pages})</span>
              <span className="font-mono text-[10px] text-blue-400">P.{activePage}</span>
            </div>
            <div className="flex-1 overflow-y-auto p-2.5 space-y-3">
              {manifest.pages.map((p) => {
                const isSelected = activePage === p.page_number;
                return (
                  <button
                    key={p.page_number}
                    onClick={() => jumpToPage(p.page_number)}
                    className={`w-full text-left rounded-md transition-all group cursor-pointer p-1 ${
                      isSelected
                        ? "ring-2 ring-blue-500 bg-blue-950/30 shadow-md"
                        : "hover:bg-slate-800/60"
                    }`}
                  >
                    <div className="relative rounded overflow-hidden border border-slate-700/80 bg-white aspect-[210/297] shadow-xs">
                      <img
                        src={getPageUrl(p.url)}
                        alt={`Page ${p.page_number}`}
                        className="w-full h-full object-cover select-none pointer-events-none"
                        loading="lazy"
                      />
                      <span className="absolute bottom-1 right-1 px-1.5 py-0.5 rounded bg-slate-900/80 text-white font-mono text-[9px] font-bold">
                        {p.page_number}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center justify-between text-[10px] text-slate-400 px-0.5">
                      <span className="font-medium group-hover:text-slate-200">Page {p.page_number}</span>
                      {isSelected && <span className="text-blue-400 font-bold">• Active</span>}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        {/* Center Canvas */}
        <div
          ref={scrollContainerRef}
          className="flex-1 overflow-y-auto overflow-x-auto p-6 md:p-8 flex flex-col items-center bg-[#090d16]"
        >
          {viewMode === "pages" ? (
            <div
              className="flex flex-col items-center gap-8 transition-all duration-150"
              style={{ width: `${currentWidthPx}px`, maxWidth: "100%" }}
            >
              {manifest?.pages && manifest.pages.length > 0 ? (
                manifest.pages.map((p) => (
                  <div
                    key={p.page_number}
                    id={`docx-page-${p.page_number}`}
                    className="w-full flex flex-col items-center relative group"
                  >
                    {/* Top page metadata label */}
                    <div className="w-full flex items-center justify-between text-[11px] font-semibold tracking-wider text-slate-500 mb-1.5 px-1 uppercase">
                      <span>ASSESSMENT REPORT</span>
                      <span className="font-mono text-slate-400">
                        PAGE {p.page_number} OF {manifest.total_pages}
                      </span>
                    </div>

                    {/* Authentic White Paper Sheet with Interactive Bookmark/URL Overlay */}
                    <div
                      className={`relative w-full bg-white rounded-xs shadow-[0_20px_50px_rgba(0,0,0,0.7)] border transition-all duration-200 hover:shadow-[0_25px_60px_rgba(0,0,0,0.85)] ${
                        highlightedPage === p.page_number
                          ? "border-blue-500 ring-4 ring-blue-500/40"
                          : "border-slate-700/50"
                      }`}
                    >
                      <img
                        src={getPageUrl(p.url)}
                        alt={`Official Assessment Report Page ${p.page_number}`}
                        className="w-full h-auto block select-none pointer-events-none"
                        loading={p.page_number <= 3 ? "eager" : "lazy"}
                      />

                      {p.links && p.links.length > 0 && (
                        <div className="absolute inset-0 z-10 pointer-events-none">
                          {p.links.map((lnk, lIdx) => {
                            const isHovered =
                              hoveredLink?.pageNum === p.page_number && hoveredLink?.idx === lIdx;
                            const targetPageObj =
                              lnk.kind === "internal" && lnk.target_page
                                ? manifest?.pages?.find((pg) => pg.page_number === lnk.target_page)
                                : undefined;

                            const boxStyle: React.CSSProperties = {
                              left: `${lnk.left_pct}%`,
                              top: `${lnk.top_pct}%`,
                              width: `${lnk.width_pct}%`,
                              height: `${lnk.height_pct}%`,
                            };

                            const commonClass =
                              "pointer-events-auto absolute rounded-xs transition-colors cursor-pointer " +
                              (lnk.kind === "internal"
                                ? "hover:bg-blue-500/18 hover:ring-1 hover:ring-blue-600/70"
                                : "hover:bg-sky-500/15 hover:ring-1 hover:ring-sky-600/70");

                            const showBelow = lnk.top_pct < 38;
                            const alignRight = lnk.left_pct > 55;

                            return (
                              <div key={lIdx}>
                                {lnk.kind === "internal" && lnk.target_page ? (
                                  <button
                                    type="button"
                                    aria-label={lnk.tooltip || `Jump to Page ${lnk.target_page}`}
                                    style={boxStyle}
                                    className={commonClass}
                                    onMouseEnter={() => setHoveredLink({ pageNum: p.page_number, idx: lIdx, link: lnk })}
                                    onMouseLeave={() => setHoveredLink(null)}
                                    onClick={() => jumpToPage(lnk.target_page!)}
                                  />
                                ) : (
                                  <a
                                    href={lnk.url || "#"}
                                    target="_blank"
                                    rel="noreferrer"
                                    aria-label={lnk.tooltip || lnk.url || "Open link"}
                                    style={boxStyle}
                                    className={commonClass}
                                    onMouseEnter={() => setHoveredLink({ pageNum: p.page_number, idx: lIdx, link: lnk })}
                                    onMouseLeave={() => setHoveredLink(null)}
                                  />
                                )}

                                {isHovered && (
                                  <div
                                    style={{
                                      left: alignRight ? undefined : `${Math.min(72, lnk.left_pct)}%`,
                                      right: alignRight ? `${Math.max(2, 100 - lnk.left_pct - lnk.width_pct)}%` : undefined,
                                      top: showBelow ? `${Math.min(92, lnk.top_pct + lnk.height_pct + 0.8)}%` : undefined,
                                      bottom: showBelow ? undefined : `${Math.min(92, 100 - lnk.top_pct + 0.8)}%`,
                                    }}
                                    className="pointer-events-none absolute z-30 w-64 rounded-lg border border-slate-700 bg-slate-950/95 text-white shadow-2xl p-2.5 backdrop-blur-sm"
                                  >
                                    {lnk.kind === "internal" && lnk.target_page ? (
                                      <div className="space-y-1.5">
                                        <div className="flex items-center justify-between gap-2 text-[11px]">
                                          <span className="font-bold text-blue-400 truncate">
                                            {lnk.label || `Page ${lnk.target_page}`}
                                          </span>
                                          <span className="shrink-0 px-1.5 py-0.5 rounded bg-blue-600/30 border border-blue-500/40 font-mono text-[10px] text-blue-200">
                                            Page {lnk.target_page}
                                          </span>
                                        </div>
                                        {lnk.target_section && (
                                          <div className="text-[10px] text-slate-300 truncate">
                                            {lnk.target_section}
                                          </div>
                                        )}
                                        {targetPageObj && (
                                          <div className="rounded border border-slate-700 bg-white overflow-hidden aspect-[210/140]">
                                            <img
                                              src={getPageUrl(targetPageObj.url)}
                                              alt={`Preview Page ${lnk.target_page}`}
                                              className="w-full h-full object-cover object-top"
                                            />
                                          </div>
                                        )}
                                        <div className="flex items-center gap-1 text-[10px] text-emerald-400 font-medium">
                                          <ChevronRight className="w-3 h-3" />
                                          <span>Click to jump directly to Page {lnk.target_page}</span>
                                        </div>
                                      </div>
                                    ) : (
                                      <div className="space-y-1">
                                        <div className="flex items-center gap-1.5 text-[11px] font-semibold text-sky-400">
                                          <ExternalLink className="w-3 h-3 shrink-0" />
                                          <span>External Link</span>
                                        </div>
                                        <div className="text-[11px] font-mono text-slate-200 break-all leading-snug">
                                          {lnk.url}
                                        </div>
                                        <div className="text-[10px] text-slate-400">
                                          Click to open in new tab
                                        </div>
                                      </div>
                                    )}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>

                    {/* Bottom Page Indicator Badge */}
                    <div className="mt-2 text-[11px] font-mono text-slate-500 font-medium">
                      Page {p.page_number} of {manifest.total_pages}
                    </div>
                  </div>
                ))
              ) : (
                <div className="text-center py-24 text-slate-400">
                  <FileText className="w-12 h-12 text-slate-600 mx-auto mb-3" />
                  <p className="text-sm font-semibold">No document pages found.</p>
                  <p className="text-xs text-slate-500 mt-1">
                    Click &ldquo;Regenerate&rdquo; above to compile the Word assessment report and render pages.
                  </p>
                </div>
              )}
            </div>
          ) : (
            /* Native PDF Engine View */
            <div className="w-full h-full min-h-[720px] flex flex-col">
              <iframe
                src={`/api/tasks/${activeTaskId}/report/docx-pdf#toolbar=1&navpanes=0&view=FitH`}
                title="Assessment Report PDF Viewer"
                className="w-full flex-1 border-none rounded-lg shadow-inner bg-slate-900"
              />
            </div>
          )}
        </div>
      </div>

      {/* Document Information Footer */}
      <div className="flex flex-wrap items-center justify-between text-xs text-slate-500 dark:text-slate-400 px-2 py-0.5 shrink-0">
        <div className="flex items-center gap-2">
          <span>Standardized Assessment Template</span>
          <span>·</span>
          <span>Exact 1:1 Page Layout</span>
          <span>·</span>
          <span>High-DPI Vector Rasterization</span>
          <span>·</span>
          <span>Emergency Blocking Annexures Included</span>
        </div>
        <div className="flex items-center gap-2">
          <span className="font-mono text-[11px]">
            {manifest ? `${manifest.total_pages} pages rendered` : "Ready"}
          </span>
          <span>·</span>
          <span>Tip: Click &ldquo;Thumbnails&rdquo; to navigate pages instantly.</span>
        </div>
      </div>
    </div>
  );
}
