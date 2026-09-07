/**
 * How a match was made.
 *
 * **The tier is part of the finding, not decoration.** `exact` > `subdomain` > `contains` >
 * `message_text`, and one of these gets quoted in a report — an earlier version conflated them
 * and returned 319 substring URLs for `dedust.io` as though they were the thing asked for. The
 * channel set was the same; the claim was not.
 */
const LABEL: Record<string, string> = {
  exact: "exact",
  subdomain: "subdomain",
  contains: "contains",
  message_text: "in message text",
};

const CLASS: Record<string, string> = {
  exact: "border-live-line text-live-text",
  subdomain: "border-surface-line-strong text-ink-body",
  // Weaker claims read quieter, so a glance down a column ranks them without reading.
  contains: "border-surface-line text-ink-muted",
  message_text: "border-surface-line text-ink-faint",
};

export function TierBadge({ tier }: { tier: string | null }) {
  if (!tier) return null;
  return (
    <span
      className={`rounded-sm border px-1.5 py-0.5 text-xs ${CLASS[tier] ?? CLASS.contains}`}
      title={`Matched as: ${LABEL[tier] ?? tier}`}
    >
      {LABEL[tier] ?? tier}
    </span>
  );
}
