/**
 * The question, stated on the card.
 *
 * The text comes from the API, which reads it from `domain/policy/labelling`. It is not
 * written here: several people answer this question independently, and a screen holding its
 * own copy of the wording is a second definition of the study's central variable.
 *
 * It sits above the buttons rather than in a help panel because the first pass over this
 * cohort was made against an unwritten criterion — one expert holding the rule in their head,
 * which works until a second person labels the same channels and answers a different question
 * without either of them noticing.
 */
import type { LabelProgress } from "@/lib/api";
import { Banner } from "@/components";

export function Criterion({ progress }: { progress: LabelProgress | null }) {
  if (!progress?.criterion) return null;
  return (
    <Banner tone="notice">
      <span className="text-ink-head">{progress.criterion}</span>
      <span className="mt-1.5 block text-ink-muted">{progress.language_note}</span>
      <span className="mt-1 block text-ink-muted">
        Not money gaming: {progress.not_money_gaming.join("; ")}.
      </span>
    </Banner>
  );
}
