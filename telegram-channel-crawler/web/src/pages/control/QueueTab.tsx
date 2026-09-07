/**
 * The queue tally, the two queue-wide actions, and why things are not finishing.
 *
 * **Most failures are not incidents.** A dead handle, an expired invite or an identifier that
 * was never a channel is an ordinary outcome and the crawl is right to stop.
 */
import { useState } from "react";
import type { QueueFailure, QueueView } from "@/lib/api";
import { control } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, Checkbox, EmptyState, Loading, Metric, MetricRow, Mono,
  PANEL_HEIGHT, Table, type Column,
} from "@/components";

export function QueueTab({ data, loading, onChanged, onNotify }: {
  data: QueueView | null;
  loading: boolean;
  onChanged: () => void;
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);

  if (loading || !data) return <Loading label="Reading the queue" />;

  async function act(what: () => Promise<unknown>, done: (n: number) => string) {
    setBusy(true);
    try {
      const result = (await what()) as Record<string, number>;
      const n = Object.values(result ?? {})[0] ?? 0;
      onNotify("ok", done(n));
      setConfirmed(false);
      onChanged();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<QueueFailure>[] = [
    { key: "task", header: "Task", width: "90px", render: (r) => <Mono>{r.task_id}</Mono> },
    { key: "type", header: "Type", width: "150px", render: (r) => r.task_type },
    { key: "status", header: "Status", width: "110px", render: (r) => r.status },
    {
      key: "tries", header: "Tries", align: "right", width: "80px",
      render: (r) => (
        // A retrying task is not FAILED, and would otherwise look like ordinary pending work
        // while failing on a loop.
        <span className={r.retry_count > 2 ? "text-risk-med-text" : "text-ink-muted"}>
          {r.retry_count}
        </span>
      ),
    },
    { key: "target", header: "Target",
      render: (r) => <Mono className="text-ink-body">{r.target ?? "—"}</Mono> },
    {
      key: "why", header: "Why",
      render: (r) =>
        r.why ? (
          <span className="text-ink-muted">{r.why}</span>
        ) : (
          <span className="text-ink-faint">
            failed before the reason was recorded
          </span>
        ),
    },
  ];

  return (
    <div className="space-y-5">
      <MetricRow>
        <Metric label="Pending" value={(data.summary.PENDING ?? 0).toLocaleString()} />
        <Metric label="Running" value={(data.summary.CLAIMED ?? 0).toLocaleString()} />
        <Metric label="Done" value={(data.summary.DONE ?? 0).toLocaleString()} />
        <Metric label="Failed" value={(data.summary.FAILED ?? 0).toLocaleString()}
                tone={(data.summary.FAILED ?? 0) > 0 ? "high" : "plain"} />
      </MetricRow>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card className="p-4">
          <CardHeader title="Retry failed tasks" />
          <p className="pt-2 text-sm text-ink-faint">
            Resets every FAILED task back to PENDING and clears its reason, because the column means
            "why this task is not done", and a pending task carries no reason yet.
          </p>
          <Button className="mt-3" disabled={busy}
                  onClick={() => act(control.retryFailed, (n) => `Requeued ${n} failed task(s).`)}>
            Retry all failed
          </Button>
        </Card>

        <Card className="p-4">
          <CardHeader title="Clear the pending queue" />
          <Banner tone="error">
            Destructive and not undoable. The discovery that produced those targets is not
            replayed. This deletes work the crawl found, not just work you asked for.
          </Banner>
          <Checkbox
            label="I understand this permanently deletes pending tasks"
            checked={confirmed}
            onChange={(e) => setConfirmed(e.target.checked)}
            className="mt-3"
          />
          <Button variant="danger" className="mt-3" disabled={busy || !confirmed}
                  onClick={() => act(control.clearPending, (n) => `Deleted ${n} pending task(s).`)}>
            Clear pending
          </Button>
        </Card>
      </div>

      <Card className="p-4">
        <CardHeader title="Why tasks are not finishing" />
        <p className="pt-2 text-sm text-ink-faint">
          <span className="text-ink-body">Most of these are not incidents.</span> A dead
          handle, an expired invite or an identifier that was never a channel is an ordinary
          outcome and the crawl is right to stop. The reason is here so those can be told
          apart from a flood wait or a bug without reading a worker log.
        </p>
        <div className="mt-3">
          <Table
            columns={columns}
            rows={data.failures}
            rowKey={(r) => r.task_id}
            maxHeight={PANEL_HEIGHT}
            empty={
              <EmptyState kind="query" title="Nothing failed and nothing is retrying"
                          detail="Every task in the queue is pending, running or done." />
            }
          />
        </div>
      </Card>
    </div>
  );
}
