/**
 * How much a scored signal weighs.
 *
 * Three tiers, and the difference matters: "names a known India-facing betting brand" is not
 * the same finding as "posts links". A flat list of reasons makes them look equal.
 */
const TIERS: Record<string, { label: string; cls: string }> = {
  critical: { label: "Critical", cls: "bg-risk-high-fill border-risk-high-line text-risk-high-text" },
  high: { label: "Critical", cls: "bg-risk-high-fill border-risk-high-line text-risk-high-text" },
  warning: { label: "Supporting", cls: "bg-risk-med-fill border-risk-med-line text-risk-med-text" },
  medium: { label: "Supporting", cls: "bg-risk-med-fill border-risk-med-line text-risk-med-text" },
  info: { label: "Context", cls: "bg-surface-page border-surface-line text-ink-faint" },
};

export function SeverityBadge({ severity }: { severity: string | null | undefined }) {
  const tier = TIERS[(severity ?? "info").toLowerCase()] ?? TIERS.info!;
  return (
    <span className={`rounded-sm border px-1.5 py-0.5 text-xs font-semibold ${tier.cls}`}>
      {tier.label}
    </span>
  );
}
