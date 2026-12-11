"use client";

import { useState, useRef } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { 
  UploadCloud, 
  Loader2, 
  FileVideo, 
  FileText, 
  CheckCircle2, 
  X, 
  Sparkles, 
  QrCode, 
  Layers, 
  ArrowRight,
  ShieldCheck,
  Video
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";

export function ManualUploadView() {
  const router = useRouter();
  const { currentUser } = useAuth();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [targetDomain, setTargetDomain] = useState("");
  const [complaintNumber, setComplaintNumber] = useState("");
  const [isUploading, setIsUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) {
      setSelectedFile(e.target.files[0]);
    }
  };

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    if (e.dataTransfer.files?.[0]) {
      const file = e.dataTransfer.files[0];
      if (file.type.startsWith("video/") || /\.(mp4|mkv|mov|avi|webm)$/i.test(file.name)) {
        setSelectedFile(file);
      } else {
        toast.error("Please drop a valid video file (MP4, MKV, MOV, AVI, WEBM).");
      }
    }
  };

  const handleUpload = async () => {
    if (!selectedFile) return;

    setIsUploading(true);
    setProgress(0);

    const formData = new FormData();
    formData.append("file", selectedFile);
    formData.append("investigator_name", currentUser?.name || "Satyam");
    formData.append("investigator_username", currentUser?.username || "satyam");
    if (targetDomain.trim()) formData.append("target_url", targetDomain.trim());
    if (complaintNumber.trim()) formData.append("complaint_id", complaintNumber.trim());

    try {
      const res = await axios.post("/api/analyze", formData, {
        headers: { "Content-Type": "multipart/form-data" },
        onUploadProgress: (progressEvent) => {
          const percent = Math.round((progressEvent.loaded * 100) / (progressEvent.total ?? 1));
          setProgress(percent);
        },
      });

      const taskId = res.data.task_id;
      toast.success(`Video uploaded successfully! Task #${taskId}`);
      router.push(`/?task=${taskId}`);
    } catch (err: any) {
      console.error(err);
      toast.error(err.response?.data?.detail || "Video analysis upload failed.");
    } finally {
      setIsUploading(false);
    }
  };

  return (
    <div className="max-w-2xl mx-auto py-3 space-y-5 font-sans">
      {/* Header Banner */}
      <div className="text-center space-y-2">
        <div className="inline-flex items-center justify-center w-11 h-11 rounded-2xl bg-slate-900 text-white dark:bg-slate-800 shadow-sm ring-1 ring-slate-900/10 dark:ring-white/10 mb-0.5">
          <UploadCloud className="w-5 h-5 text-blue-400" />
        </div>
        <div>
          <h2 className="text-xl sm:text-2xl font-bold tracking-tight text-slate-900 dark:text-white">
            Manual Evidence Upload
          </h2>
          <p className="text-xs text-slate-500 dark:text-slate-400 max-w-md mx-auto mt-0.5 font-normal">
            Upload screen recordings, CCTV captures, or mobile screencasts for automated AI OCR & transaction extraction.
          </p>
        </div>
        <div>
          <span className="inline-flex items-center gap-2 px-3 py-0.5 rounded-full bg-slate-100/90 dark:bg-slate-800/80 border border-slate-200/80 dark:border-slate-700/80 text-xs text-slate-600 dark:text-slate-300 font-medium">
            <span className="relative flex h-2 w-2">
              <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-75" />
              <span className="relative inline-flex rounded-full h-2 w-2 bg-emerald-500" />
            </span>
            <span>Investigator on Duty: <strong className="text-slate-900 dark:text-white font-semibold">{currentUser?.name || "Satyam"}</strong></span>
            <span className="text-[10px] text-slate-400 font-mono">(@{currentUser?.username || "satyam"})</span>
          </span>
        </div>
      </div>

      {/* Main Upload Card */}
      <Card className="border-slate-200/90 dark:border-slate-800 shadow-[0_8px_30px_rgba(15,23,42,0.05)] dark:shadow-none rounded-2xl bg-white dark:bg-slate-900 overflow-hidden">
        <div className="h-1 w-full bg-gradient-to-r from-blue-600 via-indigo-500 to-violet-500" />
        <CardContent className="p-6 space-y-5">
          <input
            type="file"
            accept="video/*"
            className="hidden"
            ref={fileInputRef}
            onChange={handleFileChange}
          />

          {/* Interactive Drag & Drop Area */}
          <div
            onClick={() => fileInputRef.current?.click()}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            className={`border-2 border-dashed rounded-xl p-6 sm:p-8 text-center transition-all cursor-pointer space-y-2.5 ${
              isDragging
                ? "border-blue-500 bg-blue-50/50 dark:bg-blue-950/30 scale-[0.99]"
                : "border-slate-200 dark:border-slate-800 hover:border-slate-400 dark:hover:border-slate-700 hover:bg-slate-50/50 dark:hover:bg-slate-800/30 bg-slate-50/30 dark:bg-slate-950/20"
            }`}
          >
            <div className="w-12 h-12 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 flex items-center justify-center mx-auto shadow-2xs">
              <UploadCloud className="w-6 h-6" />
            </div>

            {selectedFile ? (
              <div className="space-y-1.5 max-w-md mx-auto">
                <div className="p-2.5 bg-white dark:bg-slate-900 rounded-xl border border-slate-200/80 dark:border-slate-700 shadow-xs flex items-center justify-between gap-3">
                  <div className="flex items-center gap-2 min-w-0">
                    <div className="w-8 h-8 rounded-lg bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
                      <FileVideo className="w-4 h-4" />
                    </div>
                    <div className="text-left min-w-0">
                      <p className="text-xs font-bold text-slate-900 dark:text-white truncate">
                        {selectedFile.name}
                      </p>
                      <p className="text-[10px] text-slate-400 font-mono">
                        {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • {selectedFile.type || "video/mp4"}
                      </p>
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setSelectedFile(null);
                      if (fileInputRef.current) fileInputRef.current.value = "";
                    }}
                    className="p-1 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 dark:hover:bg-rose-950/40 transition-colors"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
                <p className="text-[11px] text-emerald-600 dark:text-emerald-400 font-semibold flex items-center justify-center gap-1">
                  <CheckCircle2 className="w-3.5 h-3.5" /> File ready for forensic processing
                </p>
              </div>
            ) : (
              <div className="space-y-1">
                <p className="text-xs sm:text-sm font-semibold text-slate-800 dark:text-slate-200">
                  Click to select video file or drag and drop
                </p>
                <p className="text-[11px] text-slate-400">
                  Supported formats: MP4, MOV, AVI, WEBM, MKV (Up to 2GB)
                </p>
              </div>
            )}
          </div>

          {/* Progress bar */}
          {isUploading && (
            <div className="space-y-1.5 p-3 bg-slate-50 dark:bg-slate-800/40 rounded-xl border border-slate-200/80 dark:border-slate-700/80">
              <div className="flex justify-between text-xs font-bold text-slate-700 dark:text-slate-200">
                <span className="flex items-center gap-1.5">
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-600" />
                  <span>Uploading Evidence Video File...</span>
                </span>
                <span className="font-mono">{progress}%</span>
              </div>
              <div className="h-2 w-full bg-slate-200 dark:bg-slate-700 rounded-full overflow-hidden">
                <div
                  className="h-full bg-blue-600 rounded-full transition-all duration-300"
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          {/* Optional Case Metadata */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                Target Website / Domain <span className="text-slate-400 font-normal">(optional)</span>
              </label>
              <input
                type="text"
                value={targetDomain}
                onChange={(e) => setTargetDomain(e.target.value)}
                placeholder="e.g. https://example-bet.com"
                className="w-full bg-slate-50/70 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
              />
            </div>
            <div className="space-y-1">
              <label className="text-[11px] font-semibold text-slate-600 dark:text-slate-400">
                Complaint ID <span className="text-slate-400 font-normal">(optional)</span>
              </label>
              <input
                type="text"
                value={complaintNumber}
                onChange={(e) => setComplaintNumber(e.target.value)}
                placeholder="e.g. 194"
                className="w-full bg-slate-50/70 dark:bg-slate-950/40 border border-slate-200 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-mono text-slate-900 dark:text-white placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500"
              />
            </div>
          </div>

          {/* Action button */}
          <button
            type="button"
            onClick={handleUpload}
            disabled={!selectedFile || isUploading}
            className={`group relative w-full h-11 rounded-xl text-xs sm:text-sm font-semibold transition-all duration-200 flex items-center justify-center gap-2 select-none ${
              !selectedFile || isUploading
                ? "bg-slate-100/90 dark:bg-slate-800/60 text-slate-500 dark:text-slate-400 border border-slate-200/90 dark:border-slate-800 cursor-not-allowed"
                : "bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-700 hover:to-indigo-700 active:scale-[0.99] text-white shadow-sm shadow-blue-600/20 hover:shadow-md cursor-pointer"
            }`}
          >
            {isUploading ? (
              <>
                <Loader2 className="w-4 h-4 animate-spin" />
                <span>Uploading & Initializing Analysis...</span>
              </>
            ) : (
              <>
                <UploadCloud className="w-4 h-4 opacity-80" />
                <span>Analyze Uploaded Evidence Video</span>
                <ArrowRight className="w-4 h-4 ml-1 opacity-70 transition-transform group-hover:translate-x-1" />
              </>
            )}
          </button>
        </CardContent>
      </Card>
    </div>
  );
}
