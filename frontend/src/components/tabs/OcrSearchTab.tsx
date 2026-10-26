import { useState, useEffect, useMemo } from "react";
import axios from "axios";
import {
  Search,
  FileText,
  Clock,
  Tag,
  Copy,
  Check,
  Loader2,
  AlertCircle,
  Eye,
  SlidersHorizontal,
  X,
  Sparkles,
  Layers
} from "lucide-react";

interface FrameTranscript {
  frame_index: number;
  timestamp: number;
  text: string;
  char_count: number;
  word_count: number;
  categories: string[];
  frame_image: string | null;
}

interface OcrTranscriptData {
  status: string;
  task_id: number;
  total_frames: number;
  total_words: number;
  top_keywords: Array<{ word: string; count: number }>;
  frames: FrameTranscript[];
}

export function OcrSearchTab({ taskId }: { taskId: string | null }) {
  const [data, setData] = useState<OcrTranscriptData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<string>("ALL");
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [previewImage, setPreviewImage] = useState<string | null>(null);

  useEffect(() => {
    if (!taskId) return;
    let isMounted = true;

    const fetchTranscript = async () => {
      setLoading(true);
      setError(null);
      try {
        const res = await axios.get<OcrTranscriptData>(`/api/tasks/${taskId}/ocr-transcript`);
        if (isMounted) {
          setData(res.data);
          setLoading(false);
        }
      } catch (err: any) {
        if (isMounted) {
          setError(err?.response?.data?.detail || err?.message || "Failed to load OCR transcript");
          setLoading(false);
        }
      }
    };

    fetchTranscript();
    return () => {
      isMounted = false;
    };
  }, [taskId]);

  const copyToClipboard = (text: string, id: string) => {
    navigator.clipboard.writeText(text);
    setCopiedKey(id);
    setTimeout(() => setCopiedKey(null), 2000);
  };

  const filteredFrames = useMemo(() => {
    if (!data?.frames) return [];
    let list = data.frames;

    if (selectedCategory !== "ALL") {
      list = list.filter((f) => f.categories.includes(selectedCategory));
    }

    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase().trim();
      list = list.filter((f) => f.text.toLowerCase().includes(q));
    }

    return list;
  }, [data, searchQuery, selectedCategory]);

  if (loading) {
    return (
      <div className="flex flex-col items-center justify-center p-16 space-y-4">
        <Loader2 className="w-8 h-8 animate-spin text-indigo-500" />
        <p className="text-sm font-medium text-slate-500 dark:text-slate-400">
          Indexing frame transcripts and building OCR search cache...
        </p>
      </div>
    );
  }

  if (error || !data || data.frames.length === 0) {
    return (
      <div className="p-8 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl max-w-2xl mx-auto my-8">
        <AlertCircle className="w-10 h-10 text-amber-500 mx-auto mb-3" />
        <h3 className="text-base font-semibold text-slate-900 dark:text-white">OCR Transcript Empty</h3>
        <p className="text-sm text-slate-500 dark:text-slate-400 mt-1">
          {error || "No text was extracted during OCR processing (frames may be unrendered or video canvas was blank)."}
        </p>
      </div>
    );
  }

  const categories = ["ALL", "Financial", "Gaming", "Authentication", "Crypto", "Incentives"];

  return (
    <div className="space-y-6 font-['Inter']">
      {/* Top Level Metric Summary Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total Analyzed Frames */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Analyzed Frames
            </span>
            <Layers className="w-4 h-4 text-indigo-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {data.total_frames}
            </span>
            <span className="text-xs text-slate-400 font-medium">frames</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            OCR scan frequency: 1 fps
          </p>
        </div>

        {/* Total Extracted Words */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Total Extracted Words
            </span>
            <FileText className="w-4 h-4 text-blue-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {data.total_words.toLocaleString()}
            </span>
            <span className="text-xs text-slate-400 font-medium">words</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Text lexicon across all scenes
          </p>
        </div>

        {/* Matching Search Results */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Matched Evidence Frames
            </span>
            <Search className="w-4 h-4 text-emerald-500" />
          </div>
          <div className="mt-3 flex items-baseline gap-2">
            <span className="text-3xl font-extrabold text-slate-900 dark:text-white">
              {filteredFrames.length}
            </span>
            <span className="text-xs text-slate-400 font-medium">hits</span>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            {searchQuery ? `Matching "${searchQuery}"` : "All video segments"}
          </p>
        </div>

        {/* Top Evidence Category */}
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
              Top Keyword Trigger
            </span>
            <Tag className="w-4 h-4 text-amber-500" />
          </div>
          <div className="mt-3">
            <span className="text-base font-bold text-slate-900 dark:text-white capitalize">
              {data.top_keywords[0]?.word || "General UI"}
            </span>
            {data.top_keywords[0] && (
              <span className="text-xs text-slate-400 font-mono ml-2">
                ({data.top_keywords[0].count}x)
              </span>
            )}
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
            Dominant text signature
          </p>
        </div>
      </div>

      {/* Top Keywords Pill Bar */}
      {data.top_keywords.length > 0 && (
        <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-xs space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-slate-500 dark:text-slate-400 flex items-center gap-1.5">
              <Sparkles className="w-3.5 h-3.5 text-amber-500" />
              Frequent Keywords (Click to filter):
            </span>
            {searchQuery && (
              <button
                onClick={() => setSearchQuery("")}
                className="text-[11px] font-semibold text-rose-500 hover:text-rose-600 flex items-center gap-1 cursor-pointer"
              >
                <X className="w-3 h-3" /> Clear Filter
              </button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {data.top_keywords.map((kw, i) => (
              <button
                key={i}
                onClick={() => setSearchQuery(kw.word)}
                className={`text-xs px-2.5 py-1 rounded-lg border font-mono transition-colors cursor-pointer flex items-center gap-1 ${
                  searchQuery.toLowerCase() === kw.word.toLowerCase()
                    ? "bg-slate-900 text-white dark:bg-white dark:text-slate-900 border-transparent shadow-xs"
                    : "bg-slate-50 dark:bg-slate-800/60 text-slate-700 dark:text-slate-300 border-slate-200/60 dark:border-slate-700/60 hover:bg-slate-100"
                }`}
              >
                <span>{kw.word}</span>
                <span className="text-[10px] opacity-60">({kw.count})</span>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Interactive Search Controls & Category Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        {/* Search Input */}
        <div className="relative flex-1 min-w-[280px]">
          <Search className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            placeholder="Search keywords, IFSC, phone numbers, game names across all frames..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            className="w-full text-xs pl-10 pr-4 py-2.5 rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-hidden focus:ring-2 focus:ring-blue-500 shadow-xs"
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        {/* Category Pills */}
        <div className="flex items-center gap-1.5 bg-slate-100 dark:bg-slate-800 p-1 rounded-xl">
          {categories.map((cat) => (
            <button
              key={cat}
              onClick={() => setSelectedCategory(cat)}
              className={`px-3 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                selectedCategory === cat
                  ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900"
              }`}
            >
              {cat}
            </button>
          ))}
        </div>
      </div>

      {/* Frame Results List */}
      <div className="space-y-3">
        {filteredFrames.length > 0 ? (
          filteredFrames.map((frame) => {
            const isMatch = searchQuery.trim().length > 0;
            return (
              <div
                key={frame.frame_index}
                className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-xs space-y-3 hover:border-slate-300 dark:hover:border-slate-700 transition-colors"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 dark:border-slate-800/80 pb-2.5">
                  <div className="flex items-center gap-2">
                    <span className="font-bold text-slate-900 dark:text-white text-xs font-mono">
                      Frame #{frame.frame_index}
                    </span>
                    <span className="text-[11px] font-mono text-slate-500 flex items-center gap-1 bg-slate-100 dark:bg-slate-800 px-2 py-0.5 rounded-md">
                      <Clock className="w-3 h-3 text-slate-400" />
                      {frame.timestamp.toFixed(1)}s
                    </span>
                    {frame.word_count > 0 && (
                      <span className="text-[10px] text-slate-400 font-sans">
                        {frame.word_count} words
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {frame.categories.map((c) => (
                      <span
                        key={c}
                        className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 dark:bg-blue-950/40 dark:text-blue-300 border border-blue-200/60 dark:border-blue-900/60"
                      >
                        {c}
                      </span>
                    ))}

                    {frame.frame_image && (
                      <button
                        onClick={() => setPreviewImage(frame.frame_image)}
                        className="text-xs text-blue-600 dark:text-blue-400 hover:underline flex items-center gap-1 font-medium ml-2 cursor-pointer"
                      >
                        <Eye className="w-3.5 h-3.5" /> Preview Frame
                      </button>
                    )}

                    <button
                      onClick={() => copyToClipboard(frame.text, `f_${frame.frame_index}`)}
                      className="text-slate-400 hover:text-slate-600 p-1 cursor-pointer"
                      title="Copy OCR text"
                    >
                      {copiedKey === `f_${frame.frame_index}` ? (
                        <Check className="w-3.5 h-3.5 text-emerald-500" />
                      ) : (
                        <Copy className="w-3.5 h-3.5" />
                      )}
                    </button>
                  </div>
                </div>

                {/* OCR Text Body */}
                <div className="text-xs text-slate-700 dark:text-slate-300 font-mono leading-relaxed bg-slate-50 dark:bg-slate-800/40 p-3 rounded-xl border border-slate-200/60 dark:border-slate-700/50 break-words select-all">
                  {frame.text || <span className="text-slate-400 italic">No text detected</span>}
                </div>
              </div>
            );
          })
        ) : (
          <div className="p-12 text-center bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl">
            <Search className="w-10 h-10 text-slate-300 dark:text-slate-600 mx-auto mb-2" />
            <h4 className="font-bold text-slate-900 dark:text-white text-sm">No Matching Frames</h4>
            <p className="text-xs text-slate-500 dark:text-slate-400 mt-1">
              No frames matched query "{searchQuery}" in category "{selectedCategory}".
            </p>
          </div>
        )}
      </div>

      {/* Frame Image Lightbox Modal */}
      {previewImage && (
        <div
          className="fixed inset-0 z-50 bg-black/80 flex items-center justify-center p-4 backdrop-blur-xs"
          onClick={() => setPreviewImage(null)}
        >
          <div
            className="bg-white dark:bg-slate-900 rounded-2xl max-w-4xl w-full overflow-hidden shadow-2xl border border-slate-200 dark:border-slate-800"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex justify-between items-center px-4 py-3 border-b border-slate-200 dark:border-slate-800">
              <span className="text-xs font-bold font-mono text-slate-800 dark:text-slate-200">
                {previewImage}
              </span>
              <button
                onClick={() => setPreviewImage(null)}
                className="text-slate-400 hover:text-slate-600 p-1 cursor-pointer"
              >
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="p-2 bg-slate-950 flex justify-center">
              <img
                src={`/${previewImage}`}
                alt="Frame Evidence"
                className="max-h-[75vh] w-auto object-contain rounded-lg"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
