import type { ReactNode } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { visibleTo } from "@/lib/nav";
import { Button } from "./Button";
import { CrawlerMark } from "./icons";

/** The frame every signed-in screen sits in. */
export function AppShell({ children }: { children: ReactNode }) {
  const { principal, signOut, can } = useAuth();
  const screens = visibleTo(can);

  return (
    <div className="min-h-screen">
      <header className="sticky top-0 z-40 border-b border-surface-line bg-surface-page/95 backdrop-blur">
        <div className="flex items-center gap-6 px-5 py-2.5">
          <span className="flex items-center gap-2 text-md font-semibold text-ink-head">
            <CrawlerMark size={17} className="text-accent" />
            Channel Crawler
          </span>

          <nav className="flex items-center gap-0.5">
            {screens.map((screen) =>
              screen.ported ? (
                <NavLink
                  key={screen.path}
                  to={screen.path}
                  className={({ isActive }) =>
                    [
                      "rounded px-2.5 py-1.5 text-base transition-colors",
                      isActive
                        ? "bg-surface-card text-ink-head"
                        : "text-ink-muted hover:text-ink-body",
                    ].join(" ")
                  }
                >
                  {screen.label}
                </NavLink>
              ) : (
                // Named, not hidden. An analyst who cannot find the Dashboard assumes it is
                // gone; saying where it still lives is the whole of what they need.
                <a
                  key={screen.path}
                  href="/streamlit"
                  className="rounded px-2.5 py-1.5 text-base text-ink-faint hover:text-ink-muted"
                  title="Still served by the old console"
                >
                  {screen.label}
                  <span className="ml-1.5 text-xs text-surface-line-strong">old</span>
                </a>
              ),
            )}
          </nav>

          <div className="ml-auto flex items-center gap-3">
            <span className="text-base text-ink-muted">
              {principal?.display_name || principal?.username}
              <span className="ml-2 text-ink-faint">{principal?.role}</span>
            </span>
            <Button onClick={() => void signOut()}>Sign out</Button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-5 py-7">{children}</main>
    </div>
  );
}
