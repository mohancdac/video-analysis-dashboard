/**
 * The jobs people are waiting on, drawn as a queue: one card per job, each with its controls.
 *
 * A dropdown is the wrong shape entirely — it shows one item at a time, hides position and
 * how long anything has waited, and makes acting on a job a two-step find-then-select.
 */
import { useState } from "react";
import type { Crawler, WaitingTask } from "@/lib/api";
import { crawl } from "@/lib/api";
import { crawlerName } from "@/lib/crawlers";
import {
  Banner, Button, Card, CardHeader, Loading, Pill, ProgressBar, ScrollArea, Select,
} from "@/components";
import { age, kindOf } from "./format";

interface Props {
  tasks: WaitingTask[];
  waiting: number;
  running: number;
  crawlers: Crawler[];
  loading: boolean;
  onChanged: (message: string) => void;
}

export function WaitingQueue({ tasks, waiting, running, crawlers, loading, onChanged }: Props) {
  if (loading) return <Card><Loading label="Reading the queue" /></Card>;

  if (tasks.length === 0) {
    return (
      <Card>
        <CardHeader title="Jobs people are waiting on" />
        <p className="px-4 py-3 text-base text-ink-muted">
          Nothing anybody is waiting on. Everything requested has finished.
        </p>
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title="Jobs people are waiting on"
        action={
          <span className="text-sm text-ink-faint">
            {waiting} waiting · {running} running
          </span>
        }
      />
      <p className="px-4 pt-3 text-sm text-ink-faint">
        The crawl's own backlog is not shown: nobody is waiting on it, and it cannot be acted
        on here.
      </p>
      <ScrollArea className="divide-y divide-surface-line">
        {tasks.map((task, position) => (
          <TaskCard
            key={task.task_id}
            task={task}
            position={position + 1}
            crawlers={crawlers}
            onChanged={onChanged}
          />
        ))}
      </ScrollArea>
    </Card>
  );
}

function TaskCard({
  task,
  position,
  crawlers,
  onChanged,
}: {
  task: WaitingTask;
  position: number;
  crawlers: Crawler[];
  onChanged: (message: string) => void;
}) {
  const [moveTo, setMoveTo] = useState<string>("");
  const [busy, setBusy] = useState(false);
  const kind = kindOf(task.task_type);

  async function act(what: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await what();
      onChanged(done);
    } catch (error) {
      onChanged(error instanceof Error ? error.message : "Could not change the task.");
    } finally {
      setBusy(false);
    }
  }

  // Only the accounts that could actually run it. Offering the whole roster would let somebody
  // pin a task to an account that can never claim it, which is a wait with no error.
  const eligible =
    task.can_be_run_by === null
      ? crawlers
      : crawlers.filter((c) => task.can_be_run_by?.includes(c.account_id));

  return (
    <div className="space-y-2.5 px-4 py-3.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex h-5 min-w-[20px] items-center justify-center rounded-full bg-surface-page px-1.5 text-xs font-bold text-ink-faint">
          {position}
        </span>
        {task.orphaned ? (
          <Pill tone="stalled">Stalled</Pill>
        ) : task.status === "CLAIMED" ? (
          <Pill tone="running">Running</Pill>
        ) : (
          <Pill tone="waiting">Waiting</Pill>
        )}
        <span className="text-md font-semibold text-ink-head">{kind.title}</span>
        <span className="font-mono text-xs text-ink-body">{task.target}</span>
        {/* A fetch carries no target identifier, so the line above is blank for exactly the
            jobs somebody is most likely to be waiting on. The channel id is what makes the
            row answerable: it is what the case file, the report and the queue all key on. */}
        {task.channel_id !== null && (
          <span className="font-mono text-xs text-ink-faint">channel {task.channel_id}</span>
        )}
        <span className="ml-auto font-mono text-xs text-ink-faint">task {task.task_id}</span>
      </div>

      <p className="text-sm text-ink-faint">
        {kind.help}, asked by{" "}
        <span className="text-ink-muted">{task.requested_by ?? "unknown"}</span>
        {task.age_seconds !== null && (
          <>
            {" "}· {task.status === "CLAIMED" ? "running for" : "waiting"} {age(task.age_seconds)}
          </>
        )}
        {task.pinned_label && <> · on <span className="text-ink-muted">{task.pinned_label}</span></>}
      </p>

      {task.fraction !== null && (
        <ProgressBar fraction={task.fraction} label={task.description} />
      )}

      {task.orphaned && <Banner tone="warning">{task.waiting_because}</Banner>}
      {!task.orphaned && task.waiting_because && (
        <Banner tone="notice">{task.waiting_because}</Banner>
      )}

      <div className="flex flex-wrap items-end gap-2">
        {task.orphaned ? (
          <Button
            disabled={busy}
            onClick={() =>
              act(
                () =>
                  crawl.release(task.task_id, "no worker running for the claiming account"),
                "Returned to the queue. A live crawler will pick it up.",
              )
            }
          >
            Return to queue
          </Button>
        ) : task.status === "CLAIMED" ? (
          task.task_type === "FETCH_HISTORY" ? (
            task.stop_requested ? (
              <p className="text-sm text-ink-faint">
                Stopping: finishing the current batch, then moving on.
              </p>
            ) : (
              <Button
                disabled={busy}
                onClick={() =>
                  act(
                    () => crawl.stop(task.task_id, "stopped from the queue panel"),
                    "Asked the worker to stop.",
                  )
                }
              >
                Stop reading
              </Button>
            )
          ) : (
            <p className="text-sm text-ink-faint">
              Running: it cannot be moved or withdrawn until it finishes.
            </p>
          )
        ) : (
          <>
            <Select
              label="Run it on"
              value={moveTo}
              onChange={(e) => setMoveTo(e.target.value)}
              options={[
                { value: "", label: "Any free crawler" },
                ...eligible.map((c) => ({ value: String(c.account_id), label: crawlerName(c) })),
              ]}
            />
            <Button
              disabled={busy}
              onClick={() =>
                act(
                  () => crawl.repoint(task.task_id, moveTo ? Number(moveTo) : null),
                  moveTo ? "Pinned to that crawler." : "Released back to the pool.",
                )
              }
            >
              Move
            </Button>
            <Button
              variant="danger"
              disabled={busy}
              onClick={() =>
                act(
                  () => crawl.cancel(task.task_id, "withdrawn from the queue panel"),
                  "Withdrawn.",
                )
              }
            >
              Cancel
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
