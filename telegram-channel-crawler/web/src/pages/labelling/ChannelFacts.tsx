/**
 * Who this channel is, and how much of it there is to read.
 *
 * The counts are here because they change what a verdict means: "no" against 12,000 words is
 * a judgement, and "no" against 40 words is closer to "unsure". The paper reports the two
 * separately, so the labeller should be able to see which one they are giving.
 */
import type { LabelCard } from "@/lib/api";
import { Mono } from "@/components";

export function ChannelFacts({ card }: { card: LabelCard }) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-xl text-ink-head">{card.title || "(no title)"}</span>
        {card.username && <Mono>@{card.username}</Mono>}
      </div>

      <div className="flex flex-wrap gap-x-4 gap-y-1 text-base text-ink-muted">
        <span>{card.member_count === null ? "members unknown"
                                          : `${card.member_count.toLocaleString()} members`}</span>
        <span>{card.language || "language unknown"}</span>
        <span>{card.counts.messages.toLocaleString()} posts</span>
        <span>{card.counts.with_text.toLocaleString()} with text</span>
        <span>{card.counts.words.toLocaleString()} words</span>
      </div>

      {card.description ? (
        <div className="rounded border border-surface-line bg-surface-page p-2.5
                        text-md text-ink-body whitespace-pre-wrap break-words">
          {card.description}
        </div>
      ) : (
        <div className="text-base italic text-ink-faint">No channel bio was collected.</div>
      )}
    </div>
  );
}
