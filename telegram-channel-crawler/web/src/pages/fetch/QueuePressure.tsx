/**
 * What each crawler already has waiting, so picking one is a decision rather than a guess.
 *
 * The pool is shown apart from the pinned columns and never summed with them: a pinned task
 * never waits behind the pool, and the pool never waits behind a pinned one.
 */
import type { PressureRow } from "@/lib/api";
import { Card, CardHeader, Loading } from "@/components";
import { age } from "./format";

export function QueuePressure({
  pinned,
  pool,
  loading,
}: {
  pinned: PressureRow[];
  pool: PressureRow | null;
  loading: boolean;
}) {
  if (loading) return <Card><Loading label="Reading the queue" /></Card>;

  if (pinned.length === 0 && !pool) {
    return (
      <Card>
        <CardHeader title="What the crawlers are doing" />
        <p className="px-4 py-3 text-base text-ink-muted">
          Nothing is queued. Whichever crawler you pick will start immediately.
        </p>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader title="What the crawlers are doing" />
      <div className="px-4 py-3">
        {pinned.length > 0 ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {pinned.map((row) => (
              <PinnedColumn key={row.account_id} row={row} />
            ))}
          </div>
        ) : (
          <p className="text-base text-ink-muted">
            No task is pinned to a specific crawler right now, so leaving{" "}
            <span className="text-ink-body">Any available crawler</span> selected will start
            soonest.
          </p>
        )}

        {pool && (
          <p className="mt-3 border-t border-surface-line pt-3 text-base text-ink-muted">
            <span className="text-ink-body">Shared pool:</span>{" "}
            {pool.pending.toLocaleString()} tasks any crawler may take ({pool.pending_human}{" "}
            requested by a person, the rest found by the crawl), {pool.running} running now.
          </p>
        )}

        <p className="mt-2 text-sm text-ink-faint">
          Pinning is exclusive: a task named for one crawler is claimable by that crawler and
          no other, so it waits behind that column however idle the rest are. Pick a busy
          account only when it is the one that can read the channel.
        </p>
      </div>
    </Card>
  );
}

//: Above this many pinned tasks, queueing another is worth a second thought.
const BUSY = 3;

function PinnedColumn({ row }: { row: PressureRow }) {
  const tone =
    row.pending === 0 ? "text-live-text" : row.pending > BUSY ? "text-risk-med-text" : "text-ink-faint";
  const waited = age(row.waiting_seconds);
  return (
    <div className="rounded border border-surface-line bg-surface-page px-3 py-2.5">
      <div className="text-md font-semibold text-ink-head">
        {row.label ?? `account ${row.account_id}`}
      </div>
      <div className={`mt-1 text-base ${tone}`}>
        {row.pending} waiting
        {row.running > 0 && <span className="text-ink-faint"> · {row.running} running</span>}
      </div>
      <div className="mt-1 text-sm text-ink-faint">
        {waited ? `oldest ${waited}` : "nothing queued"}
        {row.requesters.length > 0 && (
          <>
            <br />
            from {row.requesters.slice(0, 3).join(", ")}
            {row.requesters.length > 3 && ` +${row.requesters.length - 3}`}
          </>
        )}
      </div>
    </div>
  );
}
