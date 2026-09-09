/**
 * Operate the crawl: run workers, manage the queue, tune the knobs, watch the OCR desktops.
 *
 * Every destructive action here goes through a use case that checks the actor and audits the
 * outcome. Hiding this screen from an analyst is navigation, not a boundary.
 */
import { useCallback, useEffect, useState } from "react";
import type { ControlOverview, CrawlAccount, QueueView } from "@/lib/api";
import { control } from "@/lib/api";
import {
  Banner, Button, Card, ErrorBoundary, Loading, PageHeader, Tabs, ToastStack, type Tab,
} from "@/components";
import { useToasts } from "@/lib/useToasts";
import { OcrTab } from "./control/OcrTab";
import { OverviewTab } from "./control/OverviewTab";
import { QueueTab } from "./control/QueueTab";
import { TerminalTab } from "./control/TerminalTab";
import { TuningTab } from "./control/TuningTab";
import { WorkersTab } from "./control/WorkersTab";

const TABS: Tab[] = [
  { key: "overview", label: "Overview" },
  { key: "workers", label: "Workers & accounts" },
  { key: "queue", label: "Queue" },
  { key: "ocr", label: "OCR" },
  { key: "tuning", label: "Tuning" },
  // Last, and admin only behind `view_diagnostics`. It is where somebody goes when something
  // has already gone wrong, not part of the daily round.
  { key: "terminal", label: "Terminal" },
];

export function ControlCenter() {
  const { messages, push, dismiss } = useToasts();
  const [tab, setTab] = useState("overview");
  const [overview, setOverview] = useState<ControlOverview | null>(null);
  const [queue, setQueue] = useState<QueueView | null>(null);
  const [accounts, setAccounts] = useState<CrawlAccount[]>([]);
  // Accounts an operator took off the list. Counted even when they are not shown, so the way
  // back is visible rather than something you have to know about.
  const [removedCount, setRemovedCount] = useState(0);
  const [showRemoved, setShowRemoved] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [o, q, a] = await Promise.all([
        control.overview(),
        control.queue(),
        control.accounts(showRemoved),
      ]);
      setOverview(o);
      setQueue(q);
      setAccounts(a.accounts);
      setRemovedCount(a.removed_count);
      setFailed(null);
    } catch (error) {
      setFailed(error instanceof Error ? error.message : "Could not read the crawl state.");
    } finally {
      setLoading(false);
    }
  }, [showRemoved]);

  useEffect(() => { load(); }, [load]);

  return (
    <>
      <PageHeader
        title="Control Center"
        subtitle="Run the workers, manage the queue, tune the crawl and watch the OCR desktops. Everything here is audited against your name."
        action={<Button onClick={load} disabled={loading}>Refresh</Button>}
      />

      {failed && <Banner tone="error">{failed}</Banner>}

      {loading && !overview ? (
        <Loading label="Reading the crawl state" />
      ) : (
        <Tabs tabs={TABS} active={tab} onSelect={setTab}>
          <ErrorBoundary what={`The ${tab} tab`}>
            {tab === "overview" && overview && <OverviewTab data={overview} />}
            {tab === "workers" && (
              <WorkersTab accounts={accounts} loading={loading} onChanged={load}
                          onNotify={push} removedCount={removedCount}
                          showRemoved={showRemoved} onShowRemoved={setShowRemoved} />
            )}
            {tab === "queue" && (
              <QueueTab data={queue} loading={loading} onChanged={load} onNotify={push} />
            )}
            {tab === "ocr" && <OcrTab onNotify={push} />}
            {tab === "tuning" && <TuningTab onNotify={push} />}
            {tab === "terminal" && <TerminalTab />}
          </ErrorBoundary>
        </Tabs>
      )}

      {!loading && !overview && !failed && (
        <Card className="p-6">
          <Banner tone="warning">Nothing to show: the crawl state came back empty.</Banner>
        </Card>
      )}

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}
