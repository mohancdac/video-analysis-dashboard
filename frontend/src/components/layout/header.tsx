"use client";

import { useState, useEffect } from "react";
import { usePathname } from "next/navigation";
import { Video } from "lucide-react";
import { SystemTaskManagerModal } from "@/components/operations/SystemTaskManagerModal";
import { UserProfileMenu } from "@/components/layout/UserProfileMenu";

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
      <div className="flex items-center gap-2.5">
        <div className="w-8 h-8 rounded-lg bg-blue-600/10 dark:bg-blue-500/15 flex items-center justify-center text-blue-600 dark:text-blue-400 shadow-2xs">
          {mounted ? (
            <Video className="w-4 h-4" />
          ) : (
            <div className="w-4 h-4" />
          )}
        </div>
        <h1 className="text-sm font-bold text-slate-900 dark:text-slate-100 tracking-tight font-sans">
          Video Evidence &amp; Intel Dashboard
        </h1>
      </div>
      <div className="flex items-center gap-3">
        {mounted ? <SystemTaskManagerModal /> : <div className="h-8 w-24" />}
        {mounted ? <UserProfileMenu /> : <div className="h-8 w-32" />}
      </div>
    </header>
  );
}
