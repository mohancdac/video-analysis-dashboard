"use client";

import { useState, useEffect } from "react";
import { usePathname } from "next/navigation";
import { Video, ShieldCheck, Globe } from "lucide-react";
import { SystemTaskManagerModal } from "@/components/operations/SystemTaskManagerModal";
import { UserProfileMenu } from "@/components/layout/UserProfileMenu";
import { ThemeToggle } from "@/components/layout/ThemeToggle";

export function Header() {
  const [mounted, setMounted] = useState(false);
  const pathname = usePathname();

  useEffect(() => {
    setMounted(true);
  }, []);

  if (pathname === "/login") {
    return null;
  }

  return (
    <header className="h-14 border-b border-slate-200/90 dark:border-slate-800 bg-white/95 dark:bg-[#0f172a]/95 backdrop-blur-md flex items-center justify-between px-6 shrink-0 z-20 relative">
      <div className="flex items-center gap-3">
        <div className="w-8 h-8 rounded-lg bg-blue-600/10 dark:bg-blue-500/15 flex items-center justify-center text-blue-600 dark:text-blue-400 shadow-2xs">
          {mounted ? (
            <Globe className="w-4 h-4" />
          ) : (
            <div className="w-4 h-4" />
          )}
        </div>
        <div className="flex items-center gap-2.5">
          <h1 className="text-sm font-bold text-slate-900 dark:text-slate-100 tracking-tight font-sans">
            Gaming Website Analysis &amp; Intel Dashboard
          </h1>
          <div className="hidden lg:flex items-center gap-1.5 pl-2.5 border-l border-slate-200 dark:border-slate-800 text-[11px] text-slate-400 dark:text-slate-500 font-medium">
            <ShieldCheck className="w-3.5 h-3.5 text-blue-500/80" />
            <span>Investigation Operations</span>
          </div>
        </div>
      </div>
      <div className="flex items-center gap-2 sm:gap-3">
        {mounted ? <SystemTaskManagerModal /> : <div className="h-8 w-24" />}
        <ThemeToggle />
        {mounted ? <UserProfileMenu /> : <div className="h-8 w-32" />}
      </div>
    </header>
  );
}
