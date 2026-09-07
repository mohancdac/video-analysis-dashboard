/**
 * How far a task has got.
 *
 * A null fraction draws no bar. A resolve is one API call with no denominator, and a bar
 * filled to an invented 100% says the work finished.
 */
export function ProgressBar({ fraction, label }: { fraction: number | null; label: string }) {
  if (fraction === null) return <p className="text-base text-ink-muted">{label}</p>;
  const pct = Math.max(0, Math.min(1, fraction)) * 100;
  return (
    <div>
      <div
        role="progressbar"
        aria-valuenow={Math.round(pct)}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={label}
        className="h-1.5 w-full overflow-hidden rounded-full bg-surface-page"
      >
        <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${pct}%` }} />
      </div>
      <p className="mt-1.5 text-base text-ink-muted">{label}</p>
    </div>
  );
}
