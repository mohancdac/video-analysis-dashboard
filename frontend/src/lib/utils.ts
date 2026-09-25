import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatDurationMinSec(seconds?: number | null): string {
  if (seconds === null || seconds === undefined || isNaN(seconds)) return "0 sec";
  const totalSec = Math.round(seconds);
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  if (mins === 0) {
    return `${secs} sec`;
  }
  const minLabel = mins === 1 ? "min" : "mins";
  if (secs === 0) {
    return `${mins} ${minLabel}`;
  }
  return `${mins} ${minLabel} ${secs} sec`;
}

export function formatTimePoint(sec?: number | null): string {
  if (sec === null || sec === undefined || isNaN(sec)) return "0 sec";
  const total = Math.floor(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  if (m === 0) {
    return `${s} sec`;
  }
  const minLabel = m === 1 ? "min" : "mins";
  if (s === 0) {
    return `${m} ${minLabel}`;
  }
  return `${m} ${minLabel} ${s} sec`;
}

export function formatTimeWindowMinSec(start?: number | null, end?: number | null): string {
  return `${formatTimePoint(start)} – ${formatTimePoint(end)}`;
}

export function formatTime(seconds?: number | string | null): string {
  if (seconds === null || seconds === undefined) return "0 sec";
  if (typeof seconds === "string") {
    const match = seconds.match(/([\d.]+)[–\-]([\d.]+)/);
    if (match) {
      return formatTimeWindowMinSec(parseFloat(match[1]), parseFloat(match[2]));
    }
    const num = parseFloat(seconds);
    if (!isNaN(num)) return formatTimePoint(num);
    return seconds;
  }
  return formatTimePoint(seconds);
}

export function parseCaseName(videoName?: string | null, id?: string | number | null): string {
  if (!videoName && !id) return "Case Analysis";
  if (!videoName) return `Case #${id}`;
  let clean = videoName.replace(/\.[^/.]+$/, "").replace(/[_-]+/g, " ").trim();
  return clean || `Case #${id || ""}`;
}

