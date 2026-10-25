"use client";

import React, { useState, useEffect, useRef } from "react";
import { useRouter } from "next/navigation";
import {
  Bell,
  CheckCircle2,
  ShieldAlert,
  Cookie,
  Radio,
  CheckCheck,
  Trash2,
  ExternalLink,
  Layers,
  ArrowRight,
  Clock,
  X,
  AlertTriangle,
} from "lucide-react";
import { toast } from "sonner";
import axios from "axios";

export interface SecurityNotification {
  id: string;
  type: "evidence" | "completed" | "session" | "system" | "warning";
  title: string;
  description: string;
  timestamp: string;
  view?: string;
  read: boolean;
  priority?: "critical" | "high" | "normal";
}

const STORAGE_KEY = "video_intel_dashboard_notifications_v2";

const SEED_NOTIFICATIONS: SecurityNotification[] = [
  {
    id: "notif_465_bank",
    type: "evidence",
    title: "Beneficiary Account Detected",
    description: "Task #465 (fairplay51.vip): Direct bank transfer channel & 5 payment UI segments identified.",
    timestamp: "10 mins ago",
    view: "/?task=465&tab=banking_intel",
    read: false,
    priority: "critical",
  },
  {
    id: "notif_466_comp",
    type: "completed",
    title: "Investigation Finished",
    description: "Task #466 (patipl.com): 100% betting keyword coverage & OCR transcript indexed.",
    timestamp: "28 mins ago",
    view: "/?task=466",
    read: false,
    priority: "high",
  },
  {
    id: "notif_yt_cookies",
    type: "session",
    title: "YouTube Session Active",
    description: "Session cookies authenticated (2,623 bytes). Age-restricted 18+ crawler unlocked.",
    timestamp: "1 hour ago",
    view: "/?view=crawler",
    read: false,
    priority: "normal",
  },
  {
    id: "notif_sheet_sync",
    type: "system",
    title: "OG-PRATS Directory Synchronized",
    description: "199 seed accounts dynamically updated with central Google Sheets sync.",
    timestamp: "3 hours ago",
    view: "/?view=og_prats",
    read: false,
    priority: "normal",
  },
];

export function NotificationCenter() {
  const router = useRouter();
  const [isOpen, setIsOpen] = useState(false);
  const [filter, setFilter] = useState<"all" | "unread">("all");
  const [notifications, setNotifications] = useState<SecurityNotification[]>(SEED_NOTIFICATIONS);
  const containerRef = useRef<HTMLDivElement>(null);

  // Load persisted notifications from client localStorage
  useEffect(() => {
    if (typeof window !== "undefined") {
      try {
        const saved = localStorage.getItem(STORAGE_KEY);
        if (saved) {
          const parsed = JSON.parse(saved);
          if (Array.isArray(parsed) && parsed.length > 0) {
            setNotifications(parsed);
          }
        }
      } catch {
        // use default seeds
      }
    }
  }, []);

  // Save changes to localStorage
  const saveNotifications = (items: SecurityNotification[]) => {
    setNotifications(items);
    if (typeof window !== "undefined") {
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
      } catch {
        // ignore
      }
    }
  };

  // Close when clicking outside
  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => {
      document.removeEventListener("mousedown", handleClickOutside);
    };
  }, [isOpen]);

  const unreadCount = notifications.filter((n) => !n.read).length;

  const handleMarkAllRead = (e: React.MouseEvent) => {
    e.stopPropagation();
    const updated = notifications.map((n) => ({ ...n, read: true }));
    saveNotifications(updated);
    toast.success("All security alerts marked as read");
  };

  const handleClearAll = (e: React.MouseEvent) => {
    e.stopPropagation();
    saveNotifications([]);
    toast.info("All notifications cleared");
  };

  const handleClickItem = (notif: SecurityNotification) => {
    // Mark this specific item as read
    const updated = notifications.map((n) =>
      n.id === notif.id ? { ...n, read: true } : n
    );
    saveNotifications(updated);
    setIsOpen(false);

    // Route to destination view if provided
    if (notif.view) {
      router.push(notif.view);
    }
  };

  const handleDeleteItem = (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    const updated = notifications.filter((n) => n.id !== id);
    saveNotifications(updated);
  };

  const displayedNotifications =
    filter === "unread" ? notifications.filter((n) => !n.read) : notifications;

  const renderIcon = (type: SecurityNotification["type"]) => {
    switch (type) {
      case "evidence":
        return (
          <div className="w-7 h-7 rounded-lg bg-rose-50 dark:bg-rose-950/50 text-rose-600 dark:text-rose-400 flex items-center justify-center shrink-0 border border-rose-200 dark:border-rose-900/60 shadow-2xs">
            <ShieldAlert className="w-3.5 h-3.5" />
          </div>
        );
      case "completed":
        return (
          <div className="w-7 h-7 rounded-lg bg-emerald-50 dark:bg-emerald-950/50 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0 border border-emerald-200 dark:border-emerald-900/60 shadow-2xs">
            <CheckCircle2 className="w-3.5 h-3.5" />
          </div>
        );
      case "session":
        return (
          <div className="w-7 h-7 rounded-lg bg-amber-50 dark:bg-amber-950/50 text-amber-600 dark:text-amber-400 flex items-center justify-center shrink-0 border border-amber-200 dark:border-amber-900/60 shadow-2xs">
            <Cookie className="w-3.5 h-3.5" />
          </div>
        );
      case "system":
        return (
          <div className="w-7 h-7 rounded-lg bg-blue-50 dark:bg-blue-950/50 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0 border border-blue-200 dark:border-blue-900/60 shadow-2xs">
            <Radio className="w-3.5 h-3.5" />
          </div>
        );
      default:
        return (
          <div className="w-7 h-7 rounded-lg bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-400 flex items-center justify-center shrink-0 border border-slate-200 dark:border-slate-700">
            <Bell className="w-3.5 h-3.5" />
          </div>
        );
    }
  };

  return (
    <div className="relative" ref={containerRef}>
      {/* Trigger Button with Badge */}
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors relative"
        title="Security & Investigation Alerts"
        aria-label="Security notifications"
      >
        <Bell className="w-4 h-4" />
        {unreadCount > 0 && (
          <span className="absolute -top-1 -right-1 w-4 h-4 bg-rose-500 text-white rounded-full text-[9px] font-extrabold flex items-center justify-center shadow-xs animate-pulse">
            {unreadCount}
          </span>
        )}
      </button>

      {/* Floating Popover Drawer */}
      {isOpen && (
        <div className="absolute right-0 mt-2 w-84 sm:w-96 rounded-2xl bg-white dark:bg-[#131b2e] border border-slate-200/90 dark:border-white/10 shadow-2xl z-50 overflow-hidden animate-in fade-in zoom-in-95 duration-150 backdrop-blur-xl">
          {/* Header */}
          <div className="p-3.5 px-4 border-b border-slate-100 dark:border-slate-800/80 flex items-center justify-between bg-slate-50/70 dark:bg-slate-900/40">
            <div className="flex items-center gap-2">
              <span className="text-xs font-bold text-slate-900 dark:text-white">
                Investigation Alerts
              </span>
              {unreadCount > 0 ? (
                <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300 border border-blue-200 dark:border-blue-800">
                  {unreadCount} new
                </span>
              ) : (
                <span className="text-[10px] font-medium text-slate-400">All read</span>
              )}
            </div>

            {unreadCount > 0 && (
              <button
                onClick={handleMarkAllRead}
                className="text-[11px] font-semibold text-blue-600 dark:text-blue-400 hover:text-blue-700 dark:hover:text-blue-300 flex items-center gap-1 cursor-pointer transition-colors"
                title="Mark all as read"
              >
                <CheckCheck className="w-3.5 h-3.5" />
                <span>Mark read</span>
              </button>
            )}
          </div>

          {/* Filter Pills */}
          <div className="px-4 py-2 bg-white dark:bg-[#131b2e] border-b border-slate-100 dark:border-slate-800/60 flex items-center gap-1.5 text-xs">
            <button
              onClick={() => setFilter("all")}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-colors cursor-pointer ${
                filter === "all"
                  ? "bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-white"
                  : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
              }`}
            >
              All ({notifications.length})
            </button>
            <button
              onClick={() => setFilter("unread")}
              className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold transition-colors cursor-pointer ${
                filter === "unread"
                  ? "bg-slate-100 dark:bg-slate-800 text-slate-900 dark:text-white"
                  : "text-slate-500 hover:text-slate-800 dark:hover:text-slate-200"
              }`}
            >
              Unread ({unreadCount})
            </button>
          </div>

          {/* Notification List */}
          <div className="max-h-[360px] overflow-y-auto divide-y divide-slate-100 dark:divide-slate-800/60">
            {displayedNotifications.length === 0 ? (
              <div className="py-8 px-4 text-center space-y-1.5">
                <CheckCircle2 className="w-7 h-7 text-emerald-500 mx-auto opacity-70" />
                <p className="text-xs font-bold text-slate-700 dark:text-slate-300">
                  All caught up!
                </p>
                <p className="text-[11px] text-slate-400">
                  {filter === "unread"
                    ? "No unread security or investigation notifications."
                    : "No notifications logged yet."}
                </p>
              </div>
            ) : (
              displayedNotifications.map((notif) => (
                <div
                  key={notif.id}
                  onClick={() => handleClickItem(notif)}
                  className={`p-3.5 px-4 flex items-start gap-3 hover:bg-slate-50/80 dark:hover:bg-slate-800/40 cursor-pointer transition-all group relative ${
                    !notif.read ? "bg-blue-50/30 dark:bg-blue-950/20" : ""
                  }`}
                >
                  {/* Icon */}
                  {renderIcon(notif.type)}

                  {/* Body */}
                  <div className="flex-1 min-w-0 pr-4">
                    <div className="flex items-center justify-between gap-1 leading-tight mb-1">
                      <span className="text-xs font-bold text-slate-900 dark:text-white truncate">
                        {notif.title}
                      </span>
                      <span className="text-[10px] text-slate-400 font-medium shrink-0 flex items-center gap-1">
                        <Clock className="w-2.5 h-2.5" />
                        {notif.timestamp}
                      </span>
                    </div>

                    <p className="text-[11px] text-slate-600 dark:text-slate-300 leading-snug line-clamp-2">
                      {notif.description}
                    </p>

                    {notif.view && (
                      <div className="mt-1.5 flex items-center gap-1 text-[10px] font-semibold text-blue-600 dark:text-blue-400 group-hover:translate-x-0.5 transition-transform">
                        <span>Inspect target</span>
                        <ArrowRight className="w-2.5 h-2.5" />
                      </div>
                    )}
                  </div>

                  {/* Unread indicator / delete button */}
                  <div className="flex items-center gap-1.5 shrink-0 self-center">
                    {!notif.read && (
                      <span className="w-2 h-2 rounded-full bg-blue-600 dark:bg-blue-400 shrink-0" />
                    )}
                    <button
                      onClick={(e) => handleDeleteItem(e, notif.id)}
                      className="opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:text-rose-500 rounded transition-opacity cursor-pointer"
                      title="Dismiss notification"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          {/* Footer */}
          <div className="p-2.5 px-4 bg-slate-50/70 dark:bg-slate-900/50 border-t border-slate-100 dark:border-slate-800/80 flex items-center justify-between text-xs">
            <button
              onClick={handleClearAll}
              disabled={notifications.length === 0}
              className="text-[11px] font-medium text-slate-500 hover:text-rose-600 disabled:opacity-30 disabled:hover:text-slate-500 flex items-center gap-1 cursor-pointer transition-colors"
            >
              <Trash2 className="w-3 h-3" />
              <span>Clear all</span>
            </button>

            <button
              onClick={() => {
                setIsOpen(false);
                router.push("/?view=reports");
              }}
              className="text-[11px] font-semibold text-blue-600 dark:text-blue-400 hover:text-blue-700 dark:hover:text-blue-300 flex items-center gap-1 cursor-pointer transition-colors"
            >
              <span>Reports Library</span>
              <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
