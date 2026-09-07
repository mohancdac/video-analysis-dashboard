/**
 * "I still cannot tell — show me more."
 *
 * Stepping up is a deliberate press rather than a scroll, because the number it produces is
 * the study's measurement: how far a trained reader had to go before they knew. Scrolling
 * would record messages that passed under someone's eyes, which is a different and much
 * weaker claim.
 *
 * The steps are the machine ladder's rungs exactly, so the human curve and the classifier
 * curve go on one chart.
 */
import type { LabelCard } from "@/lib/api";
import { Button } from "@/components";

export function RevealBar({ card, shown, busy, onReveal }: {
  card: LabelCard;
  shown: number;
  busy: boolean;
  onReveal: (rung: number) => void;
}) {
  const rung = card.rung ?? 0;
  const next = card.next_rung;
  // The channel ran out before the rung did. That is not "reading further did not help" —
  // there was nothing further to read, and the two must never look the same on screen.
  const exhausted = shown < rung || next === null || shown >= card.counts.messages;

  return (
    <div className="flex flex-wrap items-center gap-3 border-t border-surface-line pt-3">
      {exhausted ? (
        <span className="text-md text-ink-muted">
          {shown >= card.counts.messages
            ? `That is every message stored for this channel (${shown.toLocaleString()}).`
            : "You are at the top of the ladder."}
        </span>
      ) : (
        <Button variant="secondary" disabled={busy} onClick={() => onReveal(next)}>
          Show more: {rung} to {next} messages{" "}
          <span className="text-ink-faint">(m)</span>
        </Button>
      )}
      <span className="text-base text-ink-muted">
        reading {shown.toLocaleString()} of {card.counts.messages.toLocaleString()} stored
      </span>
    </div>
  );
}
