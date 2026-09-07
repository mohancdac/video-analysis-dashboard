import type { ReactNode } from "react";

/**
 * A one-word state, read at a glance down a column of rows.
 *
 * `stalled` is not a louder `running`: it means nothing is behind the row.
 */
export type PillTone = "waiting" | "running" | "stalled" | "quiet" | "done";

const TONES: Record<PillTone, string> = {
  waiting: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  running: "bg-accent-fill border-accent-line text-accent-link",
  stalled: "bg-risk-high-fill border-risk-high-line text-risk-high-text",
  quiet: "bg-surface-page border-surface-line text-ink-faint",
  done: "bg-live-fill border-live-line text-live-text",
};

export function Pill({ tone, children }: { tone: PillTone; children: ReactNode }) {
  return (
    <span
      className={`inline-block rounded-full border px-2 py-0.5 text-xs font-semibold uppercase tracking-wide ${TONES[tone]}`}
    >
      {children}
    </span>
  );
}
