"use client";

import { usePathname } from "next/navigation";
import { Suspense } from "react";
import { Header } from "@/components/layout/header";
import { Sidebar } from "@/components/layout/sidebar";

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();

  // Standalone full-width view for login/register page
  if (pathname === "/login") {
    return <div className="min-h-screen w-full overflow-y-auto">{children}</div>;
  }

  // Dashboard HUD layout with Header, Sidebar, and scrollable content
  return (
    <div className="flex flex-col flex-1 min-h-0 w-full overflow-hidden bg-background text-foreground">
      <Header />
      <div className="flex flex-1 min-h-0 overflow-hidden">
        <Suspense fallback={<div className="w-72 h-full bg-white dark:bg-slate-900 border-r border-slate-200 dark:border-slate-800 hidden md:block" />}>
          <Sidebar />
        </Suspense>
        <main className="flex-1 min-h-0 h-full overflow-y-auto overflow-x-hidden bg-slate-50/70 dark:bg-[#0b0f19] p-6 relative">
          <div className="relative z-10 max-w-7xl mx-auto w-full">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
