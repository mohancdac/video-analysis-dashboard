"use client";

import React, { useEffect } from "react";
import { useRouter, usePathname } from "next/navigation";
import { useAuth } from "@/context/AuthContext";
import { Loader2, ShieldCheck } from "lucide-react";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoaded, currentUser } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  useEffect(() => {
    if (!isLoaded) {
      // Safety fail-safe: never let the verification screen hang for more than 1.5s
      const timer = setTimeout(() => {
        if (!isAuthenticated && pathname !== "/login") {
          if (typeof window !== "undefined") {
            window.location.href = "/login";
          }
        }
      }, 1500);
      return () => clearTimeout(timer);
    }

    if (!isAuthenticated && pathname !== "/login") {
      router.replace("/login");
      const fallbackTimer = setTimeout(() => {
        if (typeof window !== "undefined" && window.location.pathname !== "/login") {
          window.location.href = "/login";
        }
      }, 500);
      return () => clearTimeout(fallbackTimer);
    }
  }, [isLoaded, isAuthenticated, pathname, router]);

  // Always permit access to the login page
  if (pathname === "/login") {
    return <>{children}</>;
  }

  // Initializing auth state from localStorage
  if (!isLoaded) {
    return (
      <div className="min-h-screen w-full bg-slate-50 dark:bg-slate-950 flex flex-col items-center justify-center gap-3">
        <div className="w-12 h-12 rounded-2xl bg-[#0f2b5c] text-white flex items-center justify-center shadow-lg shadow-blue-900/20 border border-blue-800">
          <ShieldCheck className="w-6 h-6 text-blue-200 animate-pulse" />
        </div>
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">
          <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
          <span>Verifying security session...</span>
        </div>
      </div>
    );
  }

  // If unauthenticated on protected routes, show redirecting state until navigation completes
  if (!isAuthenticated || !currentUser) {
    return (
      <div className="min-h-screen w-full bg-slate-50 dark:bg-slate-950 flex flex-col items-center justify-center gap-3">
        <div className="flex items-center gap-2 text-xs font-semibold text-slate-500">
          <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
          <span>Redirecting to authentication portal...</span>
        </div>
      </div>
    );
  }

  // Authenticated user session
  return <>{children}</>;
}
