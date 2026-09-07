import type { ReactNode } from "react";

/**
 * One channel or reference in a list, openable.
 *
 * Every list of "things you can click through to" uses this — the reference network, the
 * cluster peers, the channel picker. A screen that drew its own row would drift from the
 * others in exactly the place where an analyst is comparing them.
 *
 * `onOpen` absent means there is nothing to open: an unresolved handle is a real answer, not
 * a broken link, so it renders as text rather than as a control that does nothing.
 */
export function EntityRow({ label, meta, tag, trailing, onOpen }: {
  label: ReactNode;
  meta?: ReactNode;
  /** A short qualifier — "unresolved", "mutual". */
  tag?: string;
  /** A badge or pill, right-aligned. */
  trailing?: ReactNode;
  onOpen?: () => void;
}) {
  const body = (
    <>
      <span className="min-w-0 flex-1 truncate text-left text-md">{label}</span>
      {tag && (
        <span className="shrink-0 rounded-sm border border-dashed border-risk-none-line px-1 text-xs text-risk-none-text">
          {tag}
        </span>
      )}
      {meta && <span className="shrink-0 text-sm text-ink-faint">{meta}</span>}
      {trailing && <span className="shrink-0">{trailing}</span>}
    </>
  );

  const shell = "flex w-full items-center gap-2 rounded border border-surface-line " +
                "bg-surface-page px-2.5 py-1.5";

  if (!onOpen) {
    return <div className={`${shell} text-ink-muted`}>{body}</div>;
  }
  return (
    <button
      onClick={onOpen}
      className={`${shell} text-accent-link transition-colors hover:bg-surface-line hover:text-ink-head focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60`}
    >
      {body}
    </button>
  );
}
