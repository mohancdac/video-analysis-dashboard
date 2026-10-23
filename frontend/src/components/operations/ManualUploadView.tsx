"use client";

import { useState, useRef } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { UploadCloud, Loader2, FileVideo } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { toast } from "sonner";
import { useAuth } from "@/context/AuthContext";

export function ManualUploadView() {
  const router = useRouter();
  const { currentUser } = useAuth();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [progress, setProgress] = useState(0);

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files?.[0]) {
      setSelectedFile(e.target.files[0]);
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
    <div className="max-w-2xl mx-auto py-6 space-y-6 font-sans">
      <div className="text-center space-y-2">
        <h2 className="text-2xl font-extrabold text-slate-900 flex items-center justify-center gap-2">
          <span>📂</span> Manual Evidence Upload
        </h2>
        <p className="text-sm text-slate-500 max-w-md mx-auto">
          Upload screen recordings or video files directly for OCR and AI transaction extraction.
        </p>
      </div>

      <Card className="border-slate-200 shadow-sm">
        <CardContent className="pt-6 space-y-6">
          <input
            type="file"
            accept="video/*"
            className="hidden"
            ref={fileInputRef}
            onChange={handleFileChange}
          />

          <div
            onClick={() => fileInputRef.current?.click()}
            className="border-2 border-dashed border-slate-200 rounded-xl p-8 text-center hover:border-slate-400 hover:bg-slate-50 transition-all cursor-pointer space-y-3"
          >
            <div className="w-12 h-12 rounded-full bg-slate-100 flex items-center justify-center mx-auto text-slate-500">
              <UploadCloud className="w-6 h-6" />
            </div>
            {selectedFile ? (
              <div className="space-y-1">
                <p className="text-sm font-bold text-slate-800 flex items-center justify-center gap-2">
                  <FileVideo className="w-4 h-4 text-emerald-600" />
                  {selectedFile.name}
                </p>
                <p className="text-xs text-slate-400">
                  {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB
                </p>
              </div>
            ) : (
              <div>
                <p className="text-sm font-semibold text-slate-700">
                  Click to select video file or drag and drop
                </p>
                <p className="text-xs text-slate-400 mt-1">
                  MP4, MOV, AVI, WEBM (Max 200MB)
                </p>
              </div>
            )}
          </div>

          {isUploading && (
            <div className="space-y-2">
              <div className="flex justify-between text-xs font-bold text-slate-600">
                <span>Uploading Video</span>
                <span>{progress}%</span>
              </div>
              <div className="h-2 w-full bg-slate-100 rounded-full overflow-hidden">
                <div
                  className="h-full bg-slate-900 rounded-full transition-all duration-300"
                  style={{ width: `${progress}%` }}
                />
              </div>
            </div>
          )}

          <Button
            onClick={handleUpload}
            disabled={!selectedFile || isUploading}
            className="w-full bg-slate-900 hover:bg-slate-800 text-white font-bold h-11 rounded-lg"
          >
            {isUploading ? (
              <>
                <Loader2 className="w-4 h-4 mr-2 animate-spin" />
                Analyzing Uploaded Video...
              </>
            ) : (
              "Analyze Uploaded Video"
            )}
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
