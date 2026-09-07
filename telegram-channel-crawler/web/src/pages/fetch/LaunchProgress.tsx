/**
 * The live panel for whatever launch is being followed.
 *
 * Polled at the cadence the API names. Silence is reported as silence: past the stale window
 * the panel says the task has gone quiet rather than leaving the last count on screen looking
 * current.
 */
import { useEffect, useState } from "react";
import type { FetchOptions, LaunchChain, TaskState } from "@/lib/api";
import { crawl } from "@/lib/api";
import { Banner, Button, Card, CardHeader, Loading, ProgressBar, StageRail } from "@/components";
import { age, kindOf } from "./format";

interface Props {
  launchId: string;
  options: FetchOptions;
  onClear: () => void;
  onStopped: (message: string) => void;
}

export function LaunchProgress({ launchId, options, onClear, onStopped }: Props) {
  const [chain, setChain] = useState<LaunchChain | null>(null);
  const [gone, setGone] = useState(false);

  useEffect(() => {
    let live = true;
    let timer = 0;

    async function poll() {
      try {
        const next = await crawl.chain(launchId);
        if (!live) return;
        setChain(next);
        // Stop polling once nothing is moving. A panel that keeps asking about a finished job
        // claims for the rest of the session that somebody is waiting for something.
        if (!next.finished) {
          timer = window.setTimeout(poll, next.poll_after_seconds * 1000);
        }
      } catch {
        if (live) setGone(true);
      }
    }

    poll();
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [launchId]);

  if (gone) {
    return (
      <Card>
        <CardHeader title="What the crawler is doing" />
        <div className="px-4 py-3">
          <Banner tone="notice">
            The task is no longer in the queue. It may have been cleared.
          </Banner>
          <div className="mt-3">
            <Button onClick={onClear}>Clear this panel</Button>
          </div>
        </div>
      </Card>
    );
  }

  if (!chain) return <Card><Loading label="Reading the queue" /></Card>;

  return (
    <Card>
      <CardHeader
        title="What the crawler is doing"
        action={
          chain.finished ? undefined : (
            <span className="text-sm text-ink-faint">
              refreshing every {chain.poll_after_seconds} s
            </span>
          )
        }
      />
      <div className="divide-y divide-surface-line">
        {chain.tasks.map((task) => (
          <Step key={task.task_id} task={task} options={options} onStopped={onStopped} />
        ))}
      </div>
      {chain.finished && (
        <div className="border-t border-surface-line px-4 py-3">
          <Finished tasks={chain.tasks} />
          <div className="mt-3">
            <Button onClick={onClear}>Clear this panel</Button>
          </div>
        </div>
      )}
    </Card>
  );
}

const HEADING: Record<string, string> = {
  RESOLVE_ENTITY: "1 · Identify the channel",
  JOIN_CHANNEL: "2 · Join it",
  FETCH_HISTORY: "3 · Read the messages",
  RECHECK_STATUS: "· Check it is still up",
};

function Step({
  task,
  options,
  onStopped,
}: {
  task: TaskState;
  options: FetchOptions;
  onStopped: (message: string) => void;
}) {
  const [stopping, setStopping] = useState(false);

  async function stop() {
    setStopping(true);
    try {
      await crawl.stop(task.task_id, "stopped from the progress panel");
      onStopped("Asked the worker to stop. It finishes the current batch first.");
    } catch (error) {
      onStopped(error instanceof Error ? error.message : "Could not stop the task.");
    } finally {
      setStopping(false);
    }
  }

  return (
    <div className="space-y-2.5 px-4 py-3.5">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-md font-semibold text-ink-head">
          {HEADING[task.task_type] ?? kindOf(task.task_type).title}
        </h3>
        <span className="font-mono text-xs text-ink-faint">task {task.task_id}</span>
      </div>

      <StageRail stages={options.stages.map((s) => ({ key: s.value, label: s.label }))}
                 reached={task.stage_index} failed={task.stage === "failed"} />

      <ProgressBar fraction={task.fraction} label={task.description} />

      {task.waiting_because && <Banner tone="notice">{task.waiting_because}</Banner>}

      {task.stalled && !task.finished && !task.orphaned && (
        <Banner tone="warning">
          {task.age_seconds !== null
            ? `No word from this task for ${age(task.age_seconds)}.`
            : "This task has never reported."}{" "}
          The worker may have stopped. The queue releases an abandoned claim by itself, and the
          task then returns to the front of the queue.
        </Banner>
      )}

      {task.stage === "failed" && task.last_error && (
        <Banner tone="error">Failed: {task.last_error}</Banner>
      )}

      {task.task_type === "FETCH_HISTORY" && task.status === "CLAIMED" && !task.orphaned && (
        <Button onClick={stop} disabled={stopping}>
          {stopping ? "Stopping…" : "Stop reading"}
        </Button>
      )}
    </div>
  );
}

/** What to do next, once nothing is moving. */
function Finished({ tasks }: { tasks: TaskState[] }) {
  const failed = tasks.some((t) => t.status === "FAILED");
  // A step that finished DELIBERATELY without producing work. An invite needing an admin's
  // approval is the case that matters: the resolve succeeds, queues nothing, and the panel
  // would otherwise show "Finished" against zero messages.
  const settled = tasks.find((t) => (t.note ?? "").startsWith("invite not followed"));
  const fetched = tasks.find((t) => t.task_type === "FETCH_HISTORY");

  if (failed)
    return <Banner tone="error">This investigation stopped before it finished. The reason is above.</Banner>;

  if (settled)
    return (
      <Banner tone="warning">
        Nothing was read. {settled.note}. A crawler account cannot borrow a membership, and an
        account you joined with in the Telegram app is a different account, and Telegram issues
        the access key per account. Have a crawler account approved into the channel, then read
        it by its @handle or channel id.
      </Banner>
    );

  if (fetched && fetched.status === "DONE")
    return <p className="text-base text-ink-body">Finished. {fetched.description}</p>;

  return <p className="text-base text-ink-muted">Nothing further is queued for this launch.</p>;
}
