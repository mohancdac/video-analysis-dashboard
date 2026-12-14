"use client";

import { useEffect, useState } from "react";
import axios from "axios";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Eye,
  Loader2,
  MousePointerClick,
  RefreshCw,
  Search,
  Sparkles,
  AlertCircle,
  CheckCircle2,
  Layers,
} from "lucide-react";

interface OmniElement {
  type?: string;
  bbox?: [number, number, number, number];
  interactivity?: boolean;
  content?: string;
}

interface OmniParserInspectorPanelProps {
  taskId: string | number;
  frameUrl?: string | null;
  segmentIndex: number;
  ocrFallbackText?: string;
}

export function OmniParserInspectorPanel({
  taskId,
  frameUrl,
  segmentIndex,
  ocrFallbackText,
}: OmniParserInspectorPanelProps) {
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null);
  const [filterQuery, setFilterQuery] = useState("");
  const [onlyInteractive, setOnlyInteractive] = useState(false);

  const runInspect = async () => {
    if (!taskId) return;
    setLoading(true);
    try {
      const res = await axios.post(`/api/tasks/${taskId}/omniparser-inspect`, {
        frame_url: frameUrl || null,
      });
      setResult(res.data);
    } catch (err: any) {
      setResult({
        status: "unavailable",
        detail: err?.response?.data?.detail || err?.message || "Failed to inspect frame.",
        elements: [],
        fallback_events: [],
      });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    runInspect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [taskId, frameUrl]);

  const elements: OmniElement[] = Array.isArray(result?.elements) ? result.elements : [];
  const fallbackEvents: any[] = Array.isArray(result?.fallback_events) ? result.fallback_events : [];
  const lobbyCategories: string[] = Array.isArray(result?.lobby_categories) ? result.lobby_categories : [];
  const sampleGames: string[] = Array.isArray(result?.sample_game_titles) ? result.sample_game_titles : [];

  const filteredElements = elements
    .map((el, idx) => ({ el, idx }))
    .filter(({ el }) => {
      if (onlyInteractive && !el.interactivity) return false;
      if (!filterQuery.trim()) return true;
      const q = filterQuery.toLowerCase();
      return (
        String(el.content || "").toLowerCase().includes(q) ||
        String(el.type || "").toLowerCase().includes(q)
      );
    });

  const isOnline = result?.status === "ok";

  return (
    <Card className="shadow-xs border-slate-200 dark:border-slate-800 overflow-hidden h-full flex flex-col">
      <CardHeader className="pb-3 border-b border-slate-100 dark:border-slate-800/80 bg-gradient-to-r from-indigo-50/80 via-slate-50 to-cyan-50/70 dark:from-indigo-950/30 dark:via-slate-900 dark:to-cyan-950/20">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <div className="p-1.5 rounded-lg bg-indigo-600/10 text-indigo-600 dark:text-indigo-400">
              <Eye className="w-4 h-4" />
            </div>
            <div>
              <CardTitle className="text-xs font-bold text-slate-800 dark:text-slate-100 uppercase tracking-wider font-mono">
                OmniParser Visual AI
              </CardTitle>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Segment #{segmentIndex} Grounding Boxes &amp; UI Extraction
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            {isOnline ? (
              <Badge className="bg-emerald-50 text-emerald-700 border-emerald-200 dark:bg-emerald-950/50 dark:text-emerald-300 dark:border-emerald-800 text-[10px] gap-1">
                <CheckCircle2 className="w-3 h-3" /> {elements.length} Elements
              </Badge>
            ) : result ? (
              <Badge variant="outline" className="bg-amber-50 text-amber-800 border-amber-200 dark:bg-amber-950/40 dark:text-amber-300 dark:border-amber-800 text-[10px] gap-1">
                <AlertCircle className="w-3 h-3" /> {result.status === "unavailable" ? "Server Offline" : result.status}
              </Badge>
            ) : null}

            <Button
              size="sm"
              variant="outline"
              onClick={runInspect}
              disabled={loading}
              className="h-7 px-2.5 text-[11px] font-semibold gap-1 cursor-pointer"
            >
              {loading ? <Loader2 className="w-3 h-3 animate-spin" /> : <RefreshCw className="w-3 h-3" />}
              <span>{loading ? "Parsing..." : "Inspect"}</span>
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent className="p-4 space-y-4 flex-1 flex flex-col">
        {/* Interactive Bounding Box Canvas */}
        <div className="relative bg-slate-950 rounded-xl overflow-hidden border border-slate-800 flex items-center justify-center min-h-[200px]">
          {frameUrl ? (
            <div className="relative w-full">
              <img
                src={result?.som_image_base64 ? `data:image/png;base64,${result.som_image_base64}` : `/${frameUrl.replace(/^\//, "")}`}
                alt="OmniParser Grounding Preview"
                className="w-full h-auto block object-contain"
              />
              {/* Overlay bounding boxes when raw frame is shown */}
              {!result?.som_image_base64 &&
                elements.map((el, idx) => {
                  if (!Array.isArray(el.bbox) || el.bbox.length !== 4) return null;
                  const [x1, y1, x2, y2] = el.bbox;
                  const isHovered = hoveredIdx === idx;
                  return (
                    <div
                      key={idx}
                      onMouseEnter={() => setHoveredIdx(idx)}
                      onMouseLeave={() => setHoveredIdx(null)}
                      title={`#${idx} ${el.content || el.type || ""}`}
                      style={{
                        left: `${x1 * 100}%`,
                        top: `${y1 * 100}%`,
                        width: `${Math.max(0.5, (x2 - x1) * 100)}%`,
                        height: `${Math.max(0.5, (y2 - y1) * 100)}%`,
                      }}
                      className={`absolute border transition-all pointer-events-auto ${
                        isHovered
                          ? "border-amber-400 bg-amber-400/25 z-20 ring-2 ring-amber-300"
                          : el.interactivity
                          ? "border-emerald-400/80 bg-emerald-400/10 z-10"
                          : "border-sky-400/60 bg-sky-400/5"
                      }`}
                    >
                      <span className="absolute -top-3.5 left-0 px-1 rounded bg-slate-900/90 text-[9px] font-mono text-white leading-tight">
                        {idx}
                      </span>
                    </div>
                  );
                })}
            </div>
          ) : (
            <span className="text-xs text-slate-500 italic py-12">No proof frame available for this segment.</span>
          )}
        </div>

        {/* Status notice when OmniParser server is unreachable */}
        {result && !isOnline && (
          <div className="p-2.5 rounded-lg bg-amber-50/80 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-900 text-[11px] text-amber-900 dark:text-amber-200">
            <strong>Live OmniParser Notice:</strong> {result.detail || "OmniParser service unavailable."}
          </div>
        )}

        {/* Discovered Lobby Categories & Games */}
        {(lobbyCategories.length > 0 || sampleGames.length > 0) && (
          <div className="p-3 rounded-xl bg-indigo-50/60 dark:bg-indigo-950/20 border border-indigo-200/70 dark:border-indigo-900 space-y-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold text-indigo-800 dark:text-indigo-300 uppercase font-mono">
              <Sparkles className="w-3.5 h-3.5" />
              <span>Extracted Lobby &amp; Game Labels</span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {lobbyCategories.map((c, i) => (
                <Badge key={`cat-${i}`} variant="outline" className="text-[10px] bg-white dark:bg-slate-900 border-indigo-200 dark:border-indigo-800">
                  {c}
                </Badge>
              ))}
              {sampleGames.map((g, i) => (
                <Badge key={`game-${i}`} className="text-[10px] bg-indigo-600 text-white">
                  {g}
                </Badge>
              ))}
            </div>
          </div>
        )}

        {/* Crawl-Time OmniParser Fallback Events */}
        <div className="p-3 rounded-xl bg-slate-50 dark:bg-slate-900/60 border border-slate-200/80 dark:border-slate-800 space-y-1.5">
          <div className="flex items-center justify-between text-[11px] font-bold text-slate-700 dark:text-slate-300 uppercase font-mono">
            <span className="flex items-center gap-1.5">
              <MousePointerClick className="w-3.5 h-3.5 text-emerald-600" />
              Crawl-Time Fallback Log
            </span>
            <span className="text-slate-400">{fallbackEvents.length} events</span>
          </div>
          {fallbackEvents.length === 0 ? (
            <p className="text-[11px] text-slate-500">
              Playwright DOM succeeded during crawl (0 fallback clicks needed).
            </p>
          ) : (
            <div className="space-y-1 max-h-24 overflow-y-auto">
              {fallbackEvents.map((ev, i) => (
                <div key={i} className="text-[11px] font-mono bg-white dark:bg-slate-950 px-2 py-1 rounded border border-slate-200 dark:border-slate-800 flex items-center justify-between gap-2">
                  <span className="truncate font-semibold text-emerald-700 dark:text-emerald-400">
                    [{ev.intent}] {ev.content || ev.method}
                  </span>
                  {ev.click_xy && (
                    <span className="text-[10px] text-slate-400 shrink-0">
                      ({ev.click_xy[0]}, {ev.click_xy[1]})
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Extracted Elements Table / List */}
        <div className="space-y-2 flex-1 flex flex-col min-h-0">
          <div className="flex items-center gap-2">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-2.5 top-2" />
              <input
                type="text"
                value={filterQuery}
                onChange={(e) => setFilterQuery(e.target.value)}
                placeholder="Filter extracted UI elements..."
                className="w-full h-7.5 pl-8 pr-2.5 text-[11px] rounded-lg border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-900 text-slate-800 dark:text-slate-200 focus:outline-none focus:ring-1 focus:ring-indigo-500"
              />
            </div>
            <button
              type="button"
              onClick={() => setOnlyInteractive((v) => !v)}
              className={`px-2.5 h-7.5 rounded-lg text-[10px] font-semibold border transition-colors cursor-pointer whitespace-nowrap ${
                onlyInteractive
                  ? "bg-emerald-600 text-white border-emerald-600"
                  : "bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300 border-slate-200 dark:border-slate-700"
              }`}
            >
              Clickable Only
            </button>
          </div>

          <div className="border border-slate-200 dark:border-slate-800 rounded-xl overflow-y-auto max-h-[280px] divide-y divide-slate-100 dark:divide-slate-800 bg-white dark:bg-slate-950">
            {filteredElements.length === 0 ? (
              <div className="p-4 text-center text-[11px] text-slate-400 space-y-2">
                <p>No OmniParser elements to display.</p>
                {ocrFallbackText && (
                  <div className="text-left p-2 rounded bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 font-mono text-[10px] text-slate-600 dark:text-slate-400 max-h-24 overflow-y-auto">
                    <span className="font-bold text-slate-700 dark:text-slate-300 block mb-0.5">
                      <Layers className="w-3 h-3 inline mr-1" />Segment OCR Text:
                    </span>
                    {ocrFallbackText}
                  </div>
                )}
              </div>
            ) : (
              filteredElements.map(({ el, idx }) => (
                <div
                  key={idx}
                  onMouseEnter={() => setHoveredIdx(idx)}
                  onMouseLeave={() => setHoveredIdx(null)}
                  className={`px-3 py-2 text-[11px] flex items-start justify-between gap-2 transition-colors ${
                    hoveredIdx === idx ? "bg-amber-50 dark:bg-amber-950/30" : "hover:bg-slate-50 dark:hover:bg-slate-900/60"
                  }`}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-1.5">
                      <span className="font-mono text-[10px] font-bold text-slate-400">#{idx}</span>
                      <span
                        className={`px-1.5 py-0.2 rounded text-[9px] font-mono font-semibold ${
                          el.interactivity
                            ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                            : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-400"
                        }`}
                      >
                        {el.interactivity ? "clickable" : el.type || "text"}
                      </span>
                    </div>
                    <p className="text-slate-800 dark:text-slate-200 font-medium break-words mt-0.5">
                      {el.content || "—"}
                    </p>
                  </div>
                  {Array.isArray(el.bbox) && (
                    <span className="font-mono text-[9px] text-slate-400 shrink-0">
                      [{el.bbox.map((v) => v.toFixed(2)).join(", ")}]
                    </span>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
