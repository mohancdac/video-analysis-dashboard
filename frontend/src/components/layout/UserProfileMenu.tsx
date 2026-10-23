"use client";

import React, { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import {
  User,
  ChevronDown,
  LogOut,
  LogIn,
  Users,
  Shield,
  CheckCircle2,
  Bell,
  Crown,
} from "lucide-react";
import { toast } from "sonner";

export function UserProfileMenu() {
  const router = useRouter();
  const { currentUser, users, logout, isAuthenticated } = useAuth();
  const [isOpen, setIsOpen] = useState(false);

  if (!isAuthenticated || !currentUser) {
    return (
      <Link
        href="/login"
        className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#0f2b5c] text-white text-xs font-semibold hover:bg-[#153e70] transition-colors shadow-2xs"
      >
        <LogIn className="w-3.5 h-3.5" />
        <span>Sign In</span>
      </Link>
    );
  }

  const handleSignOut = () => {
    logout();
    setIsOpen(false);
    toast.success("Signed out successfully.");
    router.push("/login");
  };

  return (
    <div className="flex items-center gap-3">
      {/* Notifications bell with badge (as in OG-PRATS header) */}
      <div className="relative">
        <button
          onClick={() => toast.info("No unread security alerts")}
          className="p-1.5 rounded-lg text-slate-500 hover:text-slate-800 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer transition-colors relative"
          title="Security Notifications"
        >
          <Bell className="w-4 h-4" />
          <span className="absolute -top-1 -right-1 w-4 h-4 bg-rose-500 text-white rounded-full text-[9px] font-extrabold flex items-center justify-center">
            4
          </span>
        </button>
      </div>

      {/* User Avatar & Info matching screenshot */}
      <div className="relative">
        <button
          onClick={() => setIsOpen(!isOpen)}
          className="flex items-center gap-2.5 py-1 px-1.5 rounded-lg hover:bg-slate-100/70 dark:hover:bg-slate-800/60 transition-colors cursor-pointer text-left"
        >
          {/* Circular avatar badge */}
          <div className={`w-8 h-8 rounded-full flex items-center justify-center font-bold text-xs shadow-2xs border ${
            currentUser.role === "Super Admin" 
              ? "bg-amber-100 dark:bg-amber-950 text-amber-800 dark:text-amber-200 border-amber-300 dark:border-amber-700" 
              : "bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-200 border-slate-300 dark:border-slate-600"
          }`}>
            {currentUser.name.charAt(0).toUpperCase()}
          </div>

          {/* Name & Role */}
          <div className="hidden sm:flex flex-col leading-tight">
            <span className="text-xs font-bold text-slate-900 dark:text-white">
              {currentUser.name}
            </span>
            {currentUser.role === "Super Admin" ? (
              <span className="text-[10px] text-amber-600 dark:text-amber-400 font-extrabold flex items-center gap-1">
                <Crown className="w-2.5 h-2.5 text-amber-500 fill-amber-500" />
                <span>Super Admin</span>
              </span>
            ) : (
              <span className="text-[10px] text-slate-400 font-medium">
                {currentUser.role}
              </span>
            )}
          </div>
        </button>

        {/* Dropdown Menu */}
        {isOpen && (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setIsOpen(false)} />
            <div className="absolute right-0 mt-2 w-72 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-xl z-50 p-3 flex flex-col gap-2.5 text-slate-800 dark:text-slate-200 animate-in fade-in zoom-in-95 duration-100">
              {/* Active User Card */}
              <div className="p-2.5 rounded-lg bg-slate-50 dark:bg-slate-800/80 border border-slate-100 dark:border-slate-700/60 flex flex-col gap-0.5">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] font-bold uppercase tracking-wider text-slate-400">
                    Signed in as
                  </span>
                  {currentUser.role === "Super Admin" ? (
                    <span className="text-[9px] font-extrabold px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300 border border-amber-300 flex items-center gap-1">
                      <Crown className="w-2.5 h-2.5 text-amber-500 fill-amber-500" />
                      <span>Super Admin</span>
                    </span>
                  ) : (
                    <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-purple-100 text-purple-800 dark:bg-purple-950 dark:text-purple-300 border border-purple-200">
                      {currentUser.role}
                    </span>
                  )}
                </div>
                <div className="text-sm font-bold text-slate-900 dark:text-white mt-0.5">
                  {currentUser.name}
                </div>
                <div className="text-xs text-blue-600 dark:text-blue-400 font-mono font-semibold">
                  @{currentUser.username}
                </div>
              </div>

              {/* Manage Users Tab Shortcut */}
              <button
                onClick={() => {
                  setIsOpen(false);
                  router.push("/?view=users");
                }}
                className="w-full flex items-center justify-between px-3 py-2 rounded-lg bg-blue-50 hover:bg-blue-100 dark:bg-blue-950/40 dark:hover:bg-blue-900/40 text-blue-700 dark:text-blue-300 text-xs font-semibold transition-colors cursor-pointer"
              >
                <div className="flex items-center gap-2">
                  <Users className="w-4 h-4" />
                  <span>Users Directory ({users.length})</span>
                </div>
                <span className="text-[10px] bg-blue-200 dark:bg-blue-800/80 px-1.5 py-0.2 rounded font-bold">
                  View
                </span>
              </button>


              {/* Footer with Sign out */}
              <div className="flex items-center justify-between pt-2 border-t border-slate-100 dark:border-slate-800 text-xs">
                <span className="text-[11px] text-slate-400">
                  Status: <span className="text-emerald-600 dark:text-emerald-400 font-semibold">Active Session</span>
                </span>
                <button
                  onClick={handleSignOut}
                  className="text-rose-500 hover:text-rose-600 flex items-center gap-1 font-semibold cursor-pointer"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  <span>Sign out</span>
                </button>
              </div>
            </div>
          </>
        )}
      </div>

      {/* Direct Sign out link as shown in screenshot next to Satyam Admin */}
      <button
        onClick={handleSignOut}
        className="text-xs text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white flex items-center gap-1 font-medium cursor-pointer transition-colors"
        title="Sign out"
      >
        <LogOut className="w-3.5 h-3.5" />
        <span className="hidden sm:inline">Sign out</span>
      </button>
    </div>
  );
}
