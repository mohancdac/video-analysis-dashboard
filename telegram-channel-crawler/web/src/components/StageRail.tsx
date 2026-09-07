/**
 * The stages of a job, with the one it has reached lit.
 *
 * A stage never reached is not drawn as done: a resolve that goes straight to the fetch skips
 * joining, and marking it complete would say a join happened.
 */
interface Props {
  stages: { key: string; label: string }[];
  /** How far it has got, or null when nothing has been reported yet. */
  reached: number | null;
  failed?: boolean;
}

export function StageRail({ stages, reached, failed = false }: Props) {
  return (
    <ol className="flex flex-wrap gap-1.5">
      {stages.map((stage, position) => {
        const past = !failed && reached !== null && position < reached;
        const now = !failed && reached !== null && position === reached;
        return (
          <li
            key={stage.key}
            aria-current={now ? "step" : undefined}
            className={[
              "rounded-full border px-2.5 py-0.5 text-xs font-semibold",
              past ? "border-live-line bg-live-fill text-live-text" : "",
              now ? "border-accent-line bg-accent-fill text-accent-link" : "",
              !past && !now ? "border-surface-line bg-surface-page text-ink-faint" : "",
            ].join(" ")}
          >
            {stage.label}
          </li>
        );
      })}
      {failed && (
        <li className="rounded-full border border-risk-high-line bg-risk-high-fill px-2.5 py-0.5 text-xs font-semibold text-risk-high-text">
          Failed
        </li>
      )}
    </ol>
  );
}
