/**
 * What the crawl is doing right now.
 *
 * `crawling` follows a running worker PROCESS, never the CLAIMED count: a claim left by a
 * dead worker once reported an active crawl for eight days with nothing running.
 */
import type { ControlOverview } from "@/lib/api";
import {
  Banner, Card, CardHeader, EmptyState, Metric, MetricRow, Mono, PANEL_HEIGHT, Table,
} from "@/components";
import { EntityPanel } from "./EntityPanel";
import { ExecutingNow } from "./ExecutingNow";
import { ProgressPanel } from "./ProgressPanel";

export function OverviewTab({ data }: { data: ControlOverview }) {
  const channels = Object.values(data.channels).reduce((a, b) => a + b, 0);
  const tasks = Object.values(data.tasks).reduce((a, b) => a + b, 0);
  const stale = !data.crawling && data.active_tasks.length > 0;

  return (
    <div className="space-y-5">
      <Banner tone={data.crawling ? "notice" : "warning"}>
        {data.crawling ? (
          <>
            <span className="font-semibold">Crawl in progress</span>:{" "}
            {data.workers_running} of {data.workers_total} workers running,{" "}
            {data.active_tasks.length} task(s) executing,{" "}
            {(data.tasks.PENDING ?? 0).toLocaleString()} queued.
          </>
        ) : (
          <>
            <span className="font-semibold">Idle</span>. No worker is running.{" "}
            {(data.tasks.PENDING ?? 0).toLocaleString()} task(s) queued.
          </>
        )}
      </Banner>

      {stale && (
        <Banner tone="warning">
          {data.active_tasks.length} task(s) are still marked as claimed by a worker that is no
          longer running. They are released automatically after {data.lease_hours}h and picked
          up by the next worker. Until then their channels cannot be re-queued.
        </Banner>
      )}

      <MetricRow>
        <Metric label="Channels" value={channels.toLocaleString()}
                hint={`${(data.channels.DONE ?? 0).toLocaleString()} crawled · ${(data.channels.DISCOVERED ?? 0).toLocaleString()} queued`} />
        <Metric label="Tasks" value={tasks.toLocaleString()}
                hint={`${(data.tasks.DONE ?? 0).toLocaleString()} done`} />
        <Metric label="Pending" value={(data.tasks.PENDING ?? 0).toLocaleString()}
                tone="medium" />
        <Metric label="Failed" value={(data.tasks.FAILED ?? 0).toLocaleString()}
                tone={(data.tasks.FAILED ?? 0) > 0 ? "high" : "plain"}
                hint="Most are ordinary outcomes; see the Queue tab" />
      </MetricRow>

      <ProgressPanel data={data} />

      <EntityPanel data={data} />

      <div className="grid gap-5 xl:grid-cols-2">
        <ExecutingNow initial={data.active_tasks} />

        <Card className="p-4">
          <CardHeader title="Recent activity" />
          <div className="mt-3">
            <Table
              columns={[
                { key: "id", header: "Task", width: "90px",
                  render: (t) => <Mono>{t.task_id}</Mono> },
                { key: "status", header: "Status", width: "110px", render: (t) => t.status },
                { key: "target", header: "Target",
                  render: (t) => <Mono className="text-ink-body">{t.target ?? "—"}</Mono> },
                { key: "when", header: "When", width: "160px",
                  render: (t) => (t.finished_at ?? "").slice(0, 16) || "—" },
              ]}
              rows={data.recent}
              rowKey={(t) => t.task_id}
              maxHeight={PANEL_HEIGHT}
              empty={<EmptyState kind="crawl" title="No activity yet"
                                 detail="No task has been recorded in this dataset." />}
            />
          </div>
        </Card>
      </div>
    </div>
  );
}
