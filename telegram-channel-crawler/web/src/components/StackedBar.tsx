import { Fragment } from "react";

export interface Segment {
  label: string;
  value: number;
  /** A background token, e.g. "bg-accent". Tokens only — no colour is defined here. */
  className: string;
}

/**
 * Parts of a whole, as one bar with a legend.
 *
 * A stacked bar rather than a percentage on its own because the parts are the finding: 49%
 * crawled reads very differently once you can see that the other half is queued rather than
 * failed. Segments below a pixel or two are still listed in the legend, so a small failed
 * count cannot disappear into the bar — which is the number somebody most needs to see.
 */
export function StackedBar({ segments, caption }: {
  segments: Segment[];
  caption?: React.ReactNode;
}) {
  const total = segments.reduce((sum, s) => sum + Math.max(0, s.value), 0);
  return (
    <div>
      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-page">
        {total > 0 &&
          segments.map((s) => (
            <div
              key={s.label}
              className={s.className}
              style={{ width: `${(Math.max(0, s.value) / total) * 100}%` }}
              title={`${s.label}: ${s.value.toLocaleString()}`}
            />
          ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-sm">
        {segments.map((s) => (
          <Fragment key={s.label}>
            <span className="flex items-center gap-1.5 text-ink-muted">
              <span className={`inline-block h-2 w-2 shrink-0 rounded-full ${s.className}`} />
              {s.label}
              <span className="font-semibold text-ink-body">{s.value.toLocaleString()}</span>
            </span>
          </Fragment>
        ))}
      </div>
      {caption && <p className="mt-2 text-sm text-ink-faint">{caption}</p>}
    </div>
  );
}
