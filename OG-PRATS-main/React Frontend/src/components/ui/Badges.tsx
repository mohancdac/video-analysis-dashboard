import type { ReactNode } from "react";
import {
  AlertOctagon,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Clock,
  Copy,
  Globe,
  HelpCircle,
  Loader2,
  Minus,
  MinusCircle,
  Send,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { IoLogoAndroid } from "react-icons/io";
import { FaApple } from "react-icons/fa";

const STATUS_META: Record<string, { icon: ReactNode; label: string }> = {
  completed: { icon: <CheckCircle2 size={11} />, label: "Completed" },
  available: { icon: <CheckCircle2 size={11} />, label: "Available" },
  pending: { icon: <Clock size={11} />, label: "Pending" },
  in_progress: { icon: <Loader2 size={11} />, label: "In Progress" },
  partially_completed: { icon: <Clock size={11} />, label: "Partially Completed" },
  not_available: { icon: <AlertTriangle size={11} />, label: "Not Available" },
  duplicate: { icon: <Copy size={11} />, label: "Duplicate" },
  unknown: { icon: <HelpCircle size={11} />, label: "Unknown" },
};

/** Renders a Work Item / Complaint status with one consistent icon set --
 * the same visual for "Completed", "Pending", etc. everywhere it appears
 * (Dashboard, Complaints, Complaint Details, Work Items, Daily Reports,
 * Re-verification). Falls back to a generic label for any status value
 * not in the known set, rather than silently rendering nothing. */
export function StatusBadge({ status }: { status: string }) {
  const meta = STATUS_META[status] ?? { icon: <HelpCircle size={11} />, label: status.replace(/_/g, " ") };
  return (
    <span className={`badge badge-status-${status}`}>
      {meta.icon}
      {meta.label}
    </span>
  );
}

/** Same label logic as StatusBadge, for contexts that need the text alone
 * (e.g. a filter checkbox) rather than the full colored badge. */
export function statusLabel(status: string): string {
  return STATUS_META[status]?.label ?? status.replace(/_/g, " ");
}

const PRIORITY_META: Record<string, { icon: ReactNode; label: string }> = {
  low: { icon: <ArrowDown size={11} />, label: "Low" },
  medium: { icon: <Minus size={11} />, label: "Medium" },
  high: { icon: <ArrowUp size={11} />, label: "High" },
  critical: { icon: <AlertOctagon size={11} />, label: "Critical" },
};

export function PriorityBadge({ priority }: { priority: string }) {
  const meta = PRIORITY_META[priority] ?? { icon: <Minus size={11} />, label: priority };
  return (
    <span className={`badge badge-priority-${priority}`}>
      {meta.icon}
      {meta.label}
    </span>
  );
}

const PLATFORM_META: Record<string, { icon: ReactNode; label: string }> = {
  website: { icon: <Globe size={13} />, label: "Website" },
  telegram: { icon: <Send size={13} />, label: "Telegram" },
  android: { icon: <IoLogoAndroid size={13} />, label: "Android" },
  ios: { icon: <FaApple size={13} />, label: "iOS" },
  other: { icon: <HelpCircle size={13} />, label: "Other" },
};

export function platformMeta(platform: string) {
  return PLATFORM_META[platform] ?? { icon: <Globe size={13} />, label: platform };
}

export function PlatformTag({ platform }: { platform: string }) {
  const meta = platformMeta(platform);
  return (
    <span className="platform-tag">
      {meta.icon}
      {meta.label}
    </span>
  );
}

const AVAILABILITY_META: Record<string, { icon: ReactNode; label: string; tone: "success" | "warning" | "danger" | "neutral" }> = {
  reachable: { icon: <Wifi size={11} />, label: "Reachable", tone: "success" },
  needs_manual_verification: { icon: <ShieldAlert size={11} />, label: "Needs Review", tone: "warning" },
  confirmed_offline: { icon: <WifiOff size={11} />, label: "Offline", tone: "danger" },
  not_checked: { icon: <MinusCircle size={11} />, label: "Not Checked", tone: "neutral" },
};

/** The automatic, read-only reachability check captured once at import
 * time for a Website target ("Automatic Detection" in the data model) --
 * deliberately styled and worded differently from StatusBadge (Reachable/
 * Needs Review/Offline/Not Checked, never Pending/Completed/Duplicate) so
 * the two are never mistaken for the same concept. This never reflects or
 * changes an analyst's own investigation conclusion (website_status). */
export function AvailabilityBadge({ status }: { status: string | null }) {
  if (!status) return null;
  const meta = AVAILABILITY_META[status] ?? { icon: <HelpCircle size={11} />, label: status.replace(/_/g, " "), tone: "neutral" as const };
  return (
    <span
      className={`badge badge-availability-${meta.tone}`}
      title="Automatic website reachability check, captured at import time -- independent of the investigation status"
    >
      {meta.icon}
      {meta.label}
    </span>
  );
}
