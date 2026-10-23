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
    <div className="flex flex-col h-screen w-full overflow-hidden">
      <Header />
      <div className="flex flex-1 overflow-hidden">
        <Suspense fallback={<div className="w-72 bg-white border-r border-slate-200 hidden md:block" />}>
          <Sidebar />
        </Suspense>
        <main className="flex-1 overflow-y-auto bg-slate-50 p-6 relative">
          <div className="relative z-10 max-w-7xl mx-auto">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
