/**
 * What each worker is doing right now, refreshed on its own timer.
 *
 * It polls `/api/control/active` rather than the whole Control Center overview: the overview
 * counts six tables and is not something to run every few seconds, so a panel that refreshed
 * through it would either be too slow to be live or far too expensive.
 *
 * **`silent_for` is the column that matters.** A CLAIMED row does not mean a worker is
 * working. Two workers once sat hung for ten and a half hours while still reporting
 * themselves as running and still holding their claims; the only evidence anywhere was that
 * their progress had stopped advancing. That number is measured on the database's clock, not
 * the worker's, because the machine that has gone quiet is exactly the one whose timestamp
 * cannot be trusted.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import type { ActiveTask } from "@/lib/api";
import { control, crawl } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, EmptyState, Mono, PANEL_HEIGHT, ProgressBar, Table,
} from "@/components";

/** How often to ask. Fast enough to read as live, slow enough to be free. */
const POLL_MS = 5000;

/** Past this many seconds with no progress report, a claim is called out rather than shown. */
const STALL_SECONDS = 300;

/**
 * The only task type that can be stopped, and the only one where stopping means anything.
 *
 * A fetch has a read loop long enough to check a flag; a resolve or a join is a single API
 * call, over before a flag could be seen. `InvestigationRepository.request_stop` scopes the
 * UPDATE the same way, so a button on any other row would be one that silently does nothing.
 */
const STOPPABLE = "FETCH_HISTORY";

function elapsed(seconds: number | null) {
  if (seconds === null) return "—";
  if (seconds < 90) return `${seconds}s`;
  const mins = Math.floor(seconds / 60);
  return mins < 90 ? `${mins}m` : `${Math.floor(mins / 60)}h${String(mins % 60).padStart(2, "0")}m`;
}

export function ExecutingNow({ initial }: { initial: ActiveTask[] }) {
  const [tasks, setTasks] = useState<ActiveTask[]>(initial);
  const [failed, setFailed] = useState(false);
  const [stopping, setStopping] = useState<number | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  // How many messages the worker reads between looks at the stop flag. Served with the
  // tasks rather than written here, so the screen cannot go on quoting a number the worker
  // stopped using.
  const [checkEvery, setCheckEvery] = useState<number | null>(null);
  // Kept in a ref so the interval closes over nothing that changes: a poller rebuilt on every
  // response drifts and, with a slow request, can end up with two timers running.
  const alive = useRef(true);

  const poll = useCallback(async () => {
    try {
      const result = await control.active();
      if (!alive.current) return;
      setTasks(result.active_tasks);
      setCheckEvery(result.stop_checked_every);
      setFailed(false);
    } catch {
      // A failed poll leaves the last good answer on screen and says so. Blanking the panel
      // would read as "nothing is running", which is the opposite of unknown.
      if (alive.current) setFailed(true);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    const timer = setInterval(poll, POLL_MS);
    void poll();
    return () => { alive.current = false; clearInterval(timer); };
  }, [poll]);

  async function stop(task: ActiveTask) {
    setStopping(task.task_id);
    try {
      await crawl.stop(task.task_id, "stopped from the Control Center");
      // Re-read rather than editing the row here. The flag lives in the task's `params` and
      // the answer to "did it take" belongs to the database, not to this component guessing
      // that its own request worked.
      await poll();
      setSaid(`Task ${task.task_id} will stop at its next progress check`
              + `${checkEvery ? `, within ${checkEvery} messages` : ""}. `
              + "Everything read so far is kept and scored.");
    } catch (error) {
      setSaid(error instanceof Error ? error.message : "Could not stop that task.");
    } finally {
      setStopping(null);
    }
  }

  const stalled = tasks.filter((t) => (t.silent_for ?? 0) >= STALL_SECONDS);

  return (
    <Card className="p-4">
      <CardHeader
        title="Executing now"
        action={<span className="text-xs text-ink-faint">refreshing every {POLL_MS / 1000}s</span>}
      />

      <p className="mb-2 text-sm text-ink-faint">
        Stopping a read ends it early at its next progress check. Everything already read is
        kept and the channel is scored on it, so a fetch stopped after 40,000 of two million
        messages is a shorter pass, not a wasted one.
      </p>

      {failed && (
        <Banner tone="warning">
          The last refresh did not come back. This is the previous answer, not a live one.
        </Banner>
      )}

      {said && <Banner tone="notice">{said}</Banner>}

      {stalled.length > 0 && (
        <Banner tone="warning">
          {stalled.length} task(s) have reported no progress for over {STALL_SECONDS / 60}{" "}
          minutes. A claim held by a hung worker still reads as running, and its channel cannot
          be re-queued until the lease expires. Release it from the Queue tab if the worker is
          gone.
        </Banner>
      )}

      <div className="mt-3">
        <Table
          columns={[
            { key: "id", header: "Task", width: "84px",
              render: (t) => <Mono>{t.task_id}</Mono> },
            { key: "type", header: "Type", width: "128px", render: (t) => t.task_type },
            // The channel, not only what the task was queued as. A FETCH_HISTORY has no
            // target identifier, so the column beside this one falls back to the channel's
            // title -- and a title is not something anybody can look the channel up by.
            { key: "channel", header: "Channel", width: "128px",
              render: (t) => t.channel_id === null
                ? <span className="text-ink-faint">{"—"}</span>
                : <Mono className="text-ink-body">{t.channel_id}</Mono> },
            { key: "target", header: "Target",
              render: (t) => <Mono className="text-ink-body">{t.target ?? "—"}</Mono> },
            {
              key: "progress", header: "Progress", width: "190px",
              render: (t) =>
                t.done === null ? (
                  <span className="text-ink-faint">{t.stage ?? "starting"}</span>
                ) : (
                  <div>
                    <ProgressBar
                      fraction={t.total ? Math.min(1, t.done / t.total) : null}
                      label={`${t.done.toLocaleString()}${t.total ? ` / ${t.total.toLocaleString()}` : ""}`}
                    />
                    {t.note && <div className="mt-0.5 text-xs text-ink-faint">{t.note}</div>}
                  </div>
                ),
            },
            {
              key: "silent", header: "Last update", align: "right", width: "110px",
              render: (t) => (
                <span className={(t.silent_for ?? 0) >= STALL_SECONDS
                  ? "text-risk-high-text" : "text-ink-muted"}>
                  {elapsed(t.silent_for)}
                </span>
              ),
            },
            {
              key: "stop", header: "", align: "right", width: "104px",
              render: (t) =>
                t.task_type !== STOPPABLE ? (
                  // Said, not hidden. A blank cell reads as a button that failed to draw;
                  // this says the row cannot be stopped and implies why -- there is nothing
                  // long-running to interrupt.
                  <span className="text-xs text-ink-faint">not a read</span>
                ) : t.stop_requested ? (
                  <span className="text-xs text-ink-muted">
                    stopping{t.stop_requested_by ? ` (${t.stop_requested_by})` : ""}
                  </span>
                ) : (
                  <Button
                    variant="danger"
                    disabled={stopping !== null}
                    onClick={() => void stop(t)}
                    className="h-control-sm px-2.5"
                  >
                    {stopping === t.task_id ? "Stopping…" : "Stop"}
                  </Button>
                ),
            },
          ]}
          rows={tasks}
          rowKey={(t) => t.task_id}
          maxHeight={PANEL_HEIGHT}
          empty={
            <EmptyState kind="query" title="Nothing executing"
                        detail="No task is claimed by a worker right now." />
          }
        />
      </div>
    </Card>
  );
}
