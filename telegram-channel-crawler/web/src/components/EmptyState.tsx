import type { ReactNode } from "react";
import { InfoIcon } from "./icons";

/**
 * Nothing found — and which kind of nothing.
 *
 * An empty result is a finding, and there are three of them. `searched` with a denominator is
 * a statement about the QUERY: we looked, across this many, and it is not there. `searched`
 * with a denominator of zero is a statement about the CRAWL: nothing of this kind has been
 * collected, so the miss says nothing about the value. `not-searched` is weaker than both:
 * nobody looked, so nothing here can be read as absence.
 *
 * A component that renders all three as "No results" destroys the difference, which is why
 * `kind` has no default.
 */
type Kind = "query" | "crawl" | "not-searched";

export function EmptyState({ kind, title, detail, note }: {
  kind: Kind;
  title: string;
  /** The sentence carrying the denominator. Without it none of the three are tellable apart. */
  detail: ReactNode;
  note?: ReactNode;
}) {
  return (
    <div className="flex items-start gap-3">
      <InfoIcon
        size={16}
        className={`mt-0.5 shrink-0 ${
          kind === "crawl" ? "text-risk-med-text" : "text-ink-faint"
        }`}
      />
      <div>
        <div className="text-md font-semibold text-ink-body">{title}</div>
        <div className="mt-1 text-base text-ink-muted">{detail}</div>
        {note && <div className="mt-1.5 text-sm text-ink-faint">{note}</div>}
      </div>
    </div>
  );
}
