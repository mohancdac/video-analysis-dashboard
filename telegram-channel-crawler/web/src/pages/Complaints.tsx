/**
 * Complaints filed from outside: what has been asked of us, and how far each has got.
 *
 * The work queue for the analysts who take their channels from the complaint-tracking tool,
 * and the one place a **failed delivery** is visible. That second job is the reason this page
 * had to exist before the webhook could be trusted: with polling, a delivery that never
 * happened is harmless because their tool asks again; with push it is a result that exists
 * here and nowhere else.
 *
 * **Nothing on this screen is stored.** Every state is derived when it is read -- from the
 * queue, the channel row and the crawl's own skip-list -- so a page left open goes stale
 * rather than wrong, and refreshing is the whole cure. It refreshes itself while it is open,
 * because "what is being read right now" is a question that stops being true in seconds.
 *
 * Filing is deliberately not here. Their tool owns the complaint-number sequence, and a
 * number we invented is one their tool cannot find.
 */
import { useCallback, useEffect, useState } from "react";
import {
  ApiError, complaints as api, crawl, type ComplaintCase, type ComplaintTarget, type Crawler,
} from "@/lib/api";
import { useToasts } from "@/lib/useToasts";
import {
  Button,
  Card,
  CardHeader,
  Column,
  EmptyState,
  Loading,
  Metric,
  MetricRow,
  Mono,
  PageHeader,
  Select,
  StackedBar,
  Table,
  ToastStack,
} from "@/components";
import { TargetRows } from "./complaints/TargetRows";
import { DELIVERY_LABEL, STATE_LABEL, STATE_ORDER, segmentsFor } from "./complaints/states";

/** How often the open complaint is re-read. Short: "reading now" is true for minutes at most. */
const REFRESH_MS = 20000;

/** States that mean a worker is on it, or about to be. What "running now" counts. */
const IN_FLIGHT = ["queued", "resolving", "crawling"];

/**
 * Counts are read defensively on purpose.
 *
 * `states` and `deliveries` were added to this response after the page existed, and an API
 * that has not been restarted yet serves rows without them. A screen that throws on a missing
 * field takes its whole panel down and reports it as "the fault is in the console" -- which is
 * true, and useless. A missing count is zero, and the rest of the page still reads.
 */
function total(counts: Record<string, number> | undefined, keys: string[]) {
  return keys.reduce((sum, key) => sum + (counts?.[key] ?? 0), 0);
}

function when(value: string | null | undefined) {
  if (!value) return "—";
  const at = new Date(value);
  return Number.isNaN(at.getTime()) ? "—" : at.toLocaleString();
}

export function Complaints() {
  const { messages, push, dismiss } = useToasts();
  const [cases, setCases] = useState<ComplaintCase[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [targets, setTargets] = useState<ComplaintTarget[] | null>(null);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [fleet, setFleet] = useState<Crawler[]>([]);
  //: Which crawler a retry runs on. Chosen once above the table rather than per row: the
  //: answer is the same for every target in a complaint, and a select in each row is a
  //: decision asked twenty times.
  const [runOn, setRunOn] = useState<string>("");

  const loadCases = useCallback(() => {
    api.list()
      .then((answer) => {
        setCases(answer.complaints);
        setFailed(null);
        // The newest complaint, so the page opens on the thing somebody is most likely to be
        // asking about rather than on an empty right-hand panel.
        setOpen((current) => current ?? answer.complaints[0]?.complaint_number ?? null);
      })
      .catch((error) => setFailed(error instanceof Error ? error.message : "Could not read the complaints."));
  }, []);

  const loadOne = useCallback((number: number) => {
    api.status(number)
      .then((answer) => {
        setTargets(answer.targets);
        setCounts(answer.counts ?? {});
      })
      .catch((error) => push("error", error instanceof Error ? error.message : "Could not read it."));
  }, [push]);

  useEffect(() => { loadCases(); }, [loadCases]);

  // The roster, once. A retry needs it and nothing else on this page does, so a failure here
  // leaves the rest of the screen alone: the picker simply offers "any crawler".
  useEffect(() => {
    crawl.crawlers().then((answer) => setFleet(answer.crawlers)).catch(() => setFleet([]));
  }, []);

  useEffect(() => {
    if (open === null) return;
    setTargets(null);
    loadOne(open);
  }, [open, loadOne]);

  // Both halves, on one timer: a complaint's channels move, and so do the counts on the list
  // beside it. Refreshing one and not the other is how the two come to disagree on screen.
  useEffect(() => {
    const timer = window.setInterval(() => {
      loadCases();
      if (open !== null) loadOne(open);
    }, REFRESH_MS);
    return () => window.clearInterval(timer);
  }, [open, loadCases, loadOne]);

  const resend = (channel: string) => {
    if (open === null) return;
    setBusy(channel);
    api.resend(open, channel)
      .then(() => {
        // It has not been sent: it is due. The dispatcher sends it on its next pass, which is
        // what keeps one sender and one set of error handling.
        push("ok", `${channel} is queued to be sent again. The dispatcher takes it within a minute.`);
        loadOne(open);
      })
      .catch((error) => push("error",
        error instanceof ApiError ? error.message : "Could not queue it again."))
      .finally(() => setBusy(null));
  };

  const retry = (raw: string) => {
    setBusy(raw);
    // The launch path, not a second queueing route: it registers the nomination, overrules
    // the crawl's skip-list for a target a person named, and honours a pinned account. A
    // button that queued a task directly would be the copy that goes one line short.
    crawl.launch({ target: raw, account_id: runOn ? Number(runOn) : null })
      .then((result) => {
        push("ok", result.message);
        if (open !== null) loadOne(open);
      })
      .catch((error) => push("error",
        error instanceof ApiError ? error.message : "Could not queue it again."))
      .finally(() => setBusy(null));
  };

  const chosen = cases?.find((c) => c.complaint_number === open) ?? null;
  const running = cases?.reduce((sum, c) => sum + total(c.states, IN_FLIGHT), 0) ?? 0;
  const dead = cases?.reduce((sum, c) => sum + (c.deliveries?.dead ?? 0), 0) ?? 0;
  const ready = cases?.reduce((sum, c) => sum + (c.states?.ready ?? 0), 0) ?? 0;

  const columns: Column<ComplaintCase>[] = [
    {
      key: "number",
      header: "Complaint",
      render: (row) => (
        <div>
          <Mono>{row.complaint_number}</Mono>
          <div className="text-sm text-ink-faint">{row.filed_by ?? "—"}</div>
        </div>
      ),
    },
    {
      key: "progress",
      header: "Its channels",
      render: (row) => (
        <div className="min-w-[13rem]">
          <StackedBar
            segments={segmentsFor(row.states ?? {})}
            caption={`${row.targets ?? 0} named`}
          />
        </div>
      ),
    },
    {
      key: "delivered",
      header: "Told them",
      align: "right",
      render: (row) => (
        <div>
          <div>{row.deliveries?.delivered ?? 0} of {row.targets ?? 0}</div>
          {(row.deliveries?.dead ?? 0) > 0 && (
            <div className="text-sm text-risk-high-text">
              {row.deliveries?.dead} {(DELIVERY_LABEL.dead ?? "gave up").toLowerCase()}
            </div>
          )}
        </div>
      ),
    },
    {
      key: "last",
      header: "Last added",
      render: (row) => (
        <div>
          <div>{when(row.last_added_at)}</div>
          {(row.submissions ?? 1) > 1 && (
            <div className="text-sm text-ink-faint">{row.submissions} filings</div>
          )}
        </div>
      ),
    },
    {
      key: "open",
      header: "",
      align: "right",
      render: (row) => (
        <Button
          className="h-control-sm px-2.5"
          variant={row.complaint_number === open ? "primary" : "secondary"}
          onClick={() => setOpen(row.complaint_number)}
        >
          Open
        </Button>
      ),
    },
  ];

  return (
    <div className="space-y-4">
      <PageHeader
        title="Complaints"
        subtitle={
          "Filed by the complaint-tracking tool, worked by the crawl, and pushed back as each "
          + "channel finishes. Everything here is read fresh: nothing about a channel's "
          + "progress is stored."
        }
      />

      <MetricRow>
        <Metric label="Complaints" value={cases?.length ?? "—"}
                hint="Newest first. Their numbers, not ours." />
        <Metric label="Being worked now" value={running}
                hint="Waiting, resolving or being read, across every complaint." />
        <Metric label="Channels ready" value={ready}
                hint="A crawl completed. A report can be issued for these." />
        <Metric label="Deliveries given up on" value={dead} tone={dead ? "high" : "plain"}
                hint="Their tool was never told. Open the complaint and send it again." />
      </MetricRow>

      {failed && (
        <Card className="p-4">
          <EmptyState kind="query" title="The complaints could not be read." detail={failed}
                      note="The register is a plain read; a failure here is usually the API being restarted." />
        </Card>
      )}

      <Card>
        <CardHeader
          title="The register"
          action={<Button className="h-control-sm px-2.5" onClick={loadCases}>Refresh</Button>}
        />
        <div className="p-4">
          {cases === null ? (
            <Loading label="Reading the complaints" />
          ) : (
            <Table
              columns={columns}
              rows={cases}
              rowKey={(row) => row.complaint_number}
              maxHeight={360}
              empty={
                <EmptyState
                  kind="crawl"
                  title="Nothing has been filed yet."
                  detail="No complaint has reached this deployment. Their tool files them through POST /api/complaints."
                  note="This page shows what was filed; it cannot file one, because their tool owns the numbering."
                />
              }
            />
          )}
        </div>
      </Card>

      {chosen && (
        <Card>
          <CardHeader
            title={`Complaint ${chosen.complaint_number}`}
            action={
              <Button className="h-control-sm px-2.5" onClick={() => loadOne(chosen.complaint_number)}>
                Refresh
              </Button>
            }
          />
          <div className="space-y-3 p-4">
            <p className="text-sm text-ink-faint">
              Filed by {chosen.filed_by ?? "—"} on {when(chosen.received_at)}
              {(chosen.submissions ?? 1) > 1 && `, added to ${chosen.submissions} times`}.
              {chosen.note && ` "${chosen.note}"`}
            </p>

            {/* The same counts as the bar on the row above, in words. A bar says the shape and
                a number says how many, and somebody reading a complaint needs both. */}
            <p className="text-sm text-ink-muted">
              {STATE_ORDER.filter((state) => (counts[state] ?? 0) > 0)
                .map((state) => `${counts[state]} ${(STATE_LABEL[state] ?? state).toLowerCase()}`)
                .join(" · ") || "no channels"}
            </p>

            <div className="flex flex-wrap items-end gap-3">
              <Select
                label="Retry runs on"
                value={runOn}
                onChange={(e) => setRunOn(e.target.value)}
                options={[
                  { value: "", label: "Any free crawler" },
                  ...fleet.map((c) => ({
                    value: String(c.account_id),
                    label: `${c.name}${c.worker_running ? "" : " (worker stopped)"}`
                      + ` — ${c.invites_used}/${c.invite_cap} invite checks used`,
                  })),
                ]}
              />
              <p className="pb-1.5 text-sm text-ink-faint">
                A pinned crawler is the only one that can take the job. It cannot fall back, so
                a crawler at its invite cap, or one with no read access, leaves the target
                waiting rather than passing it on.
              </p>
            </div>

            {targets === null
              ? <Loading label="Reading its channels" />
              : <TargetRows targets={targets} busy={busy} onResend={resend} onRetry={retry} />}
          </div>
        </Card>
      )}

      <ToastStack messages={messages} onDismiss={dismiss} />
    </div>
  );
}
