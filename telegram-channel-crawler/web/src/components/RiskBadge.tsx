import { Mono } from "./Mono";

/**
 * A channel's risk verdict, with its provenance.
 *
 * **A score a person set and a score a model produced are different claims**, and these
 * documents get handed on. When they disagree BOTH travel: "the model said 12, we say 85" is
 * the finding, and rendering one number makes the override unreviewable.
 */
export interface Risk {
  score: number | null;
  classification: string | null;
  /** "analyst" when a person overruled the classifier, "classifier" otherwise. */
  source?: string | null;
  set_by?: string | null;
  reason?: string | null;
  /** The classifier's own numbers, kept even when a person has overruled them. */
  classifier_classification?: string | null;
  classifier_score?: number | null;
}

type Band = "high" | "med" | "low" | "none";

const BAND_CLASS: Record<Band, string> = {
  high: "bg-risk-high-fill border-risk-high-line text-risk-high-text",
  med: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  // Grey, not green. A low-risk channel is not good news, it is simply not the target.
  low: "bg-risk-low-fill border-risk-low-line text-risk-low-text",
  // No fill, dashed. Low and Unassessed are both grey and must never merge: "looked and found
  // nothing" and "nobody has looked" are different claims.
  none: "border-dashed border-risk-none-line text-risk-none-text",
};

export function bandFor(risk: Risk): Band {
  if (risk.score === null || risk.classification === null) return "none";
  if (risk.score >= 70) return "high";
  if (risk.score >= 30) return "med";
  return "low";
}

export function RiskBadge({ risk, compact = false }: { risk: Risk; compact?: boolean }) {
  const band = bandFor(risk);
  const label = risk.classification ?? "Unassessed";
  const manual = risk.source === "analyst";
  // The two numbers disagree only when a person overruled the model. Shown then, and only
  // then — repeating an identical number twice is noise that trains the reader to skip it.
  const disagrees =
    manual &&
    risk.classifier_score !== null &&
    risk.classifier_score !== undefined &&
    risk.classifier_score !== risk.score;

  return (
    <div className="inline-flex flex-col gap-1">
      <span className="inline-flex items-center gap-1.5">
        <span
          className={`rounded-sm border px-2 py-0.5 text-sm font-semibold ${BAND_CLASS[band]}`}
        >
          {label}
          {risk.score !== null && ` · ${risk.score}`}
        </span>
        {manual && !compact && (
          <span className="rounded-sm border border-surface-line px-1.5 py-0.5 text-xs text-ink-muted">
            analyst
          </span>
        )}
      </span>

      {manual && (
        <span className="text-xs text-ink-faint">
          set by <span className="text-ink-muted">{risk.set_by || "an analyst"}</span>
          {disagrees && (
            <>
              {" · classifier said "}
              <Mono className="text-ink-faint">
                {risk.classifier_classification} {risk.classifier_score}
              </Mono>
            </>
          )}
        </span>
      )}
    </div>
  );
}
