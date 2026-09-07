import type { ReactNode } from "react";

/**
 * One number and what it counts.
 *
 * `hint` is not decoration: a count with no denominator or no caveat is the shape most of the
 * wrong readings on this console took.
 */
export function Metric({ label, value, hint, tone = "plain" }: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "plain" | "high" | "medium" | "low" | "none";
}) {
  const TONE = {
    plain: "text-ink-head",
    high: "text-risk-high-text",
    medium: "text-risk-med-text",
    low: "text-risk-low-text",
    none: "text-risk-none-text",
  } as const;
  return (
    <div className="rounded border border-surface-line bg-surface-card px-3.5 py-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-ink-faint">{label}</div>
      <div className={`mt-1 text-xl font-semibold ${TONE[tone]}`}>{value}</div>
      {hint && <div className="mt-1 text-sm text-ink-faint">{hint}</div>}
    </div>
  );
}

/** A row of metrics that wraps rather than shrinking the numbers to fit. */
export function MetricRow({ children }: { children: ReactNode }) {
  return <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{children}</div>;
}
