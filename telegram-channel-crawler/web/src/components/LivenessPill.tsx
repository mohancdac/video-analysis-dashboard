/**
 * Whether a channel is still up.
 *
 * **Not checked is not Live.** `bans.status` returns `unchecked` until somebody deliberately
 * looks, and a crawl is not a status check — a restricted channel serves an empty history with
 * no error. Most of the corpus has never been checked, so this state is the common one and it
 * must read as absence of information, never as a clean bill of health. Hollow and dashed,
 * like an unassessed risk band, for exactly the same reason.
 */
export interface Liveness {
  state: string | null;
  label?: string | null;
  checked_at?: string | null;
  checked_by?: string | null;
  stale?: boolean;
  age_days?: number | null;
}

const STATE_CLASS: Record<string, string> = {
  live: "bg-live-fill border-live-line text-live-text",
  banned: "bg-risk-high-fill border-risk-high-line text-risk-high-text",
  gone: "bg-surface-card border-surface-line text-ink-muted",
  unchecked: "border-dashed border-risk-none-line text-risk-none-text",
};

export function LivenessPill({ status }: { status: Liveness }) {
  const state = (status.state ?? "unchecked").toLowerCase();
  const cls = STATE_CLASS[state] ?? STATE_CLASS.unchecked!;
  const unchecked = state === "unchecked";

  return (
    <span
      // Dimmed past the stale window: an old answer is still shown, but never as though it
      // were current.
      className={[
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-sm",
        cls,
        status.stale && !unchecked ? "opacity-60" : "",
      ].join(" ")}
      title={
        status.checked_by
          ? `Checked by ${status.checked_by}${status.checked_at ? ` · ${status.checked_at}` : ""}`
          : "Nobody has checked this channel"
      }
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${
          unchecked ? "border border-current" : "bg-current"
        }`}
      />
      {status.label ?? (unchecked ? "Not checked" : state)}
      {status.stale && status.age_days ? (
        <span className="text-ink-faint">· {status.age_days}d</span>
      ) : null}
    </span>
  );
}
