import type { ReactNode } from "react";

/**
 * A tab strip carrying a count per tab.
 *
 * The count is on the tab because it is often the finding: "Unassessed (5,442)" against
 * "Low Risk (4,610)" says more about the crawl than either table does.
 */
export interface Tab {
  key: string;
  label: string;
  count?: number;
  tone?: "high" | "medium" | "low" | "none" | "plain";
}

const TONE = {
  high: "text-risk-high-text",
  medium: "text-risk-med-text",
  low: "text-risk-low-text",
  none: "text-risk-none-text",
  plain: "text-ink-muted",
} as const;

export function Tabs({ tabs, active, onSelect, children }: {
  tabs: Tab[];
  active: string;
  onSelect: (key: string) => void;
  children?: ReactNode;
}) {
  return (
    <div>
      <div role="tablist" className="flex flex-wrap gap-1 border-b border-surface-line">
        {tabs.map((tab) => {
          const on = tab.key === active;
          return (
            <button
              key={tab.key}
              role="tab"
              aria-selected={on}
              onClick={() => onSelect(tab.key)}
              className={[
                "-mb-px rounded-t border-b-2 px-3 py-2 text-md transition-colors",
                "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
                on
                  ? "border-accent text-ink-head"
                  : "border-transparent text-ink-muted hover:text-ink-body",
              ].join(" ")}
            >
              {tab.label}
              {tab.count !== undefined && (
                <span className={`ml-1.5 ${on ? TONE[tab.tone ?? "plain"] : "text-ink-faint"}`}>
                  {tab.count.toLocaleString()}
                </span>
              )}
            </button>
          );
        })}
      </div>
      <div role="tabpanel" className="pt-4">
        {children}
      </div>
    </div>
  );
}
