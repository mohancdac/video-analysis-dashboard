/**
 * How far the crawl has got — as two different questions, kept apart.
 *
 * **Channels and tasks do not answer the same thing** and averaging them would hide both.
 * Channels say how much of what we know about has been read; tasks say how much queued work
 * has been done. Live at the time of writing they were 49% and 68%.
 *
 * **The channel figure can go DOWN while you are making progress**, and that is not a bug.
 * Every crawl discovers more channels, so the denominator grows with the numerator. Measured
 * two hours apart on the live dataset: 5,538 of 11,126 (49.8%) then 5,924 of 11,981 (49.4%) —
 * 386 more channels read, and the percentage fell. Said on the panel, because a progress bar
 * that goes backwards with no explanation is worse than no progress bar.
 */
import type { ControlOverview } from "@/lib/api";
import { Card, CardHeader, StackedBar, type Segment } from "@/components";

function pct(part: number, whole: number) {
  return whole > 0 ? `${((part / whole) * 100).toFixed(1)}%` : "—";
}

export function ProgressPanel({ data }: { data: ControlOverview }) {
  const done = data.channels.DONE ?? 0;
  const discovered = data.channels.DISCOVERED ?? 0;
  const restricted = data.channels.RESTRICTED ?? 0;
  const other = Object.entries(data.channels)
    .filter(([k]) => !["DONE", "DISCOVERED", "RESTRICTED"].includes(k))
    .reduce((sum, [, v]) => sum + v, 0);
  const channels = done + discovered + restricted + other;

  const tasksDone = data.tasks.DONE ?? 0;
  const pending = data.tasks.PENDING ?? 0;
  const failed = data.tasks.FAILED ?? 0;
  const claimed = data.tasks.CLAIMED ?? 0;
  const cancelled = data.tasks.CANCELLED ?? 0;
  const tasks = tasksDone + pending + failed + claimed + cancelled;

  const channelSegments: Segment[] = [
    { label: "Crawled", value: done, className: "bg-accent" },
    { label: "Waiting", value: discovered, className: "bg-risk-med-text" },
    { label: "Restricted", value: restricted, className: "bg-risk-high-text" },
    ...(other > 0 ? [{ label: "Other", value: other, className: "bg-surface-line-strong" }] : []),
  ];

  const taskSegments: Segment[] = [
    { label: "Done", value: tasksDone, className: "bg-accent" },
    { label: "Pending", value: pending, className: "bg-risk-med-text" },
    { label: "Running", value: claimed, className: "bg-live-text" },
    { label: "Failed", value: failed, className: "bg-risk-high-text" },
    ...(cancelled > 0
      ? [{ label: "Cancelled", value: cancelled, className: "bg-surface-line-strong" }]
      : []),
  ];

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader
          title="Channels read"
          action={<span className="text-lg font-semibold text-ink-head">{pct(done, channels)}</span>}
        />
        <div className="p-4">
          <StackedBar
            segments={channelSegments}
            caption={
              <>
                {done.toLocaleString()} of {channels.toLocaleString()} channels we know about.
                This can fall while the crawl is working: every pass discovers new channels, so
                the total grows along with the number read.
              </>
            }
          />
        </div>
      </Card>

      <Card>
        <CardHeader
          title="Queue worked through"
          action={<span className="text-lg font-semibold text-ink-head">{pct(tasksDone, tasks)}</span>}
        />
        <div className="p-4">
          <StackedBar
            segments={taskSegments}
            caption={
              <>
                {tasksDone.toLocaleString()} of {tasks.toLocaleString()} jobs ever queued.
                A different question from the one on the left: a channel takes a resolve and a
                fetch, and some jobs are re-checks of channels already read.
              </>
            }
          />
        </div>
      </Card>
    </div>
  );
}
