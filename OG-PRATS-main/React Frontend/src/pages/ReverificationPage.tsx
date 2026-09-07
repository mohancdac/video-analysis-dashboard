import { Fragment, useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import * as XLSX from "xlsx";
import { RefreshCw, Play, CheckCircle2, X, Settings2, Zap, Download, History } from "lucide-react";
import { apiGet, apiPost, apiPut } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { StatusBadge } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { formatIntervalMinutes } from "../utils/date";
import type { ReverificationResponse } from "../types/reverification";

interface RecentCheck {
  id: string;
  checked_at: string | null;
  previous_status: string | null;
  new_status: string;
  raw_verdict: string | null;
  verdict_detail: string | null;
  http_status: number | null;
  triggered_by: string;
}

/** The last N checks for ONE website. Fetched only when a row is actually
 * expanded (`enabled`), so opening this page doesn't fire a request per
 * row for hundreds of websites. */
function CheckHistoryRow({ targetId, colSpan }: { targetId: string; colSpan: number }) {
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["reverification-checks", targetId],
    queryFn: () => apiGet<RecentCheck[]>(`/reverification/${targetId}/checks`, { limit: 10 }),
  });

  return (
    <tr>
      <td colSpan={colSpan} style={{ background: "var(--bg-subtle, #f7f8fa)" }}>
        <div style={{ padding: "8px 12px" }}>
          {isLoading && <span className="text-muted" style={{ fontSize: 12 }}>Loading history…</span>}
          {isError && (
            <span style={{ fontSize: 12, color: "var(--danger)" }}>
              Could not load check history.{" "}
              <button className="link-button" onClick={() => refetch()}>Retry</button>
            </span>
          )}
          {data && data.length === 0 && (
            <span className="text-muted" style={{ fontSize: 12 }}>No checks recorded yet for this website.</span>
          )}
          {data && data.length > 0 && (
            <table className="data-table" style={{ margin: 0 }}>
              <thead>
                <tr>
                  <th>Checked At</th><th>Result</th><th>Changed From</th><th>HTTP</th><th>Detail</th><th>Trigger</th>
                </tr>
              </thead>
              <tbody>
                {data.map((check) => (
                  <tr key={check.id}>
                    <td style={{ whiteSpace: "nowrap" }}>
                      {check.checked_at ? new Date(check.checked_at).toLocaleString() : "—"}
                    </td>
                    <td><StatusBadge status={check.new_status} /></td>
                    <td>
                      {/* Only meaningful when the status actually moved --
                          showing "not_available -> not_available" on every
                          row would be noise. */}
                      {check.previous_status && check.previous_status !== check.new_status
                        ? <StatusBadge status={check.previous_status} />
                        : <span className="text-faint">no change</span>}
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>{check.http_status ?? "—"}</td>
                    <td className="text-muted" style={{ fontSize: 12 }} title={check.verdict_detail ?? ""}>
                      {check.verdict_detail || check.raw_verdict || "—"}
                    </td>
                    <td className="text-faint" style={{ fontSize: 11.5 }}>
                      {check.triggered_by === "manual" ? "Check Now"
                        : check.triggered_by === "initial_check" ? "Initial"
                        : "Scheduled"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </td>
    </tr>
  );
}

function useReverification() {
  return useQuery({
    queryKey: ["reverification"],
    queryFn: () => apiGet<ReverificationResponse>("/reverification"),
    // The whole point of this page is to reflect checks the BACKGROUND
    // scheduler runs on its own, with nobody clicking anything -- without
    // this, the table only ever updates on mutations made from THIS page
    // itself (Settings save, Start, etc.), and otherwise silently goes
    // stale the moment the tab is left open, even while the backend
    // keeps checking things right on schedule. Same 30s cadence the
    // Dashboard's own Re-Resolution panel already polls this exact query
    // key at.
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
}

interface HistoryExportRow {
  target_id: string;
  complaint_number: string;
  target_name: string;
  target_url: string | null;
  checked_at: string | null;
  previous_status: string | null;
  new_status: string;
  raw_verdict: string | null;
  http_status: number | null;
  final_url: string | null;
  verdict_detail: string | null;
  check_interval_minutes: number | null;
  triggered_by: string;
  attempt_number: number;
}

interface HistoryExportSummary {
  total_unique_websites: number;
  total_verification_attempts: number;
  available: number;
  not_available: number;
  recovered: number;
  still_unavailable: number;
  failed_checks: number;
  websites_checked_today: number;
  websites_recovered_today: number;
  websites_changed_status: number;
  last_checked_at: string | null;
  next_check_at: string | null;
  current_checking_interval_minutes: number;
}

function statusLabel(status: string | null): string {
  if (!status) return "Not yet checked";
  return status.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Every recorded check, one row per attempt -- never overwritten, never
 * summarized away. This is the append-only audit trail
 * (reverification_checks) exported exactly as stored, joined with the
 * Complaint/Work Item it belongs to. Current status (shown elsewhere on
 * this page) is a completely separate, live-updated table -- this sheet
 * never reflects back into it. */
function buildHistoryRows(history: HistoryExportRow[]) {
  return history.map((h) => {
    const checkedAt = h.checked_at ? new Date(h.checked_at) : null;
    return {
      "Complaint Number": h.complaint_number,
      "Work Item / Website": h.target_name,
      "Work Item ID": h.target_id,
      "Website URL": h.target_url ?? "",
      "Verification Date": checkedAt ? checkedAt.toLocaleDateString() : "",
      "Verification Time": checkedAt ? checkedAt.toLocaleTimeString() : "",
      "Previous Status": statusLabel(h.previous_status),
      "Current Status": statusLabel(h.new_status),
      "HTTP/Response Status": h.http_status ?? "",
      "Final URL / Redirect URL": h.final_url ?? "",
      "Availability Result": h.raw_verdict ? h.raw_verdict.replace(/\b\w/g, (c) => c.toUpperCase()) : "",
      "Error/Failure Reason": h.verdict_detail ?? "",
      "Checking Interval": h.check_interval_minutes != null ? formatIntervalMinutes(h.check_interval_minutes) : "",
      "Triggered By": h.triggered_by === "manual" ? "Manual (Check Now)" : h.triggered_by === "initial_check" ? "Initial Check" : "Scheduled",
      "Verification Attempt #": h.attempt_number,
    };
  });
}

function buildSummaryRows(summary: HistoryExportSummary) {
  const rows: { Metric: string; Value: string | number }[] = [
    { Metric: "Total Unique Websites Under Re-Resolution", Value: summary.total_unique_websites },
    { Metric: "Total Verification Attempts", Value: summary.total_verification_attempts },
    { Metric: "Available", Value: summary.available },
    { Metric: "Not Available", Value: summary.not_available },
    { Metric: "Recovered (all time)", Value: summary.recovered },
    { Metric: "Still Unavailable", Value: summary.still_unavailable },
    { Metric: "Failed Checks (all time)", Value: summary.failed_checks },
    { Metric: "Websites Checked Today", Value: summary.websites_checked_today },
    { Metric: "Websites Recovered Today", Value: summary.websites_recovered_today },
    { Metric: "Websites That Changed Status (last check)", Value: summary.websites_changed_status },
    { Metric: "Last Checked At", Value: summary.last_checked_at ? new Date(summary.last_checked_at).toLocaleString() : "—" },
    { Metric: "Next Scheduled Check At", Value: summary.next_check_at ? new Date(summary.next_check_at).toLocaleString() : "—" },
    { Metric: "Current Checking Interval", Value: formatIntervalMinutes(summary.current_checking_interval_minutes) },
  ];
  return rows;
}

const INTERVAL_OPTIONS = [
  { minutes: 30, label: "30 minutes" },
  { minutes: 60, label: "1 hour" },
  { minutes: 180, label: "3 hours" },
  { minutes: 360, label: "6 hours" },
  { minutes: 720, label: "12 hours" },
  { minutes: 1440, label: "24 hours" },
];

function ReverificationSettingsPanel({ canEdit }: { canEdit: boolean }) {
  const queryClient = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [selected, setSelected] = useState<number | null>(null);
  const [saveMessage, setSaveMessage] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["reverification-settings"],
    queryFn: () => apiGet<{ default_interval_minutes: number; allowed_interval_minutes: number[] }>("/reverification/settings"),
  });

  const saveMutation = useMutation({
    mutationFn: (minutes: number) =>
      apiPut<{ updated: boolean; default_interval_minutes: number; indicators_rescheduled: number; error?: string }>(
        "/reverification/settings", { default_interval_minutes: minutes },
      ),
    onSuccess: (result) => {
      if (!result.updated) {
        setSaveMessage(result.error ?? "Could not update the interval.");
        return;
      }
      queryClient.invalidateQueries({ queryKey: ["reverification-settings"] });
      queryClient.invalidateQueries({ queryKey: ["reverification"] });
      setSaveMessage(`Saved -- ${result.indicators_rescheduled} monitored website(s) rescheduled to the new interval.`);
    },
  });

  const currentMinutes = data?.default_interval_minutes;

  return (
    <div className="state-block" style={{ padding: "14px 16px", alignItems: "flex-start", textAlign: "left", marginBottom: 18 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", width: "100%" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <Settings2 size={15} style={{ color: "var(--text-muted)" }} />
          <span style={{ fontWeight: 600, fontSize: 13.5 }}>Re-Resolution Settings</span>
          {currentMinutes != null && (
            <span className="badge badge-availability-neutral">Current interval: {formatIntervalMinutes(currentMinutes)}</span>
          )}
        </div>
        {canEdit && (
          <button className="link-button" onClick={() => { setSelected(currentMinutes ?? 180); setExpanded((e) => !e); setSaveMessage(null); }}>
            {expanded ? "Close" : "Change"}
          </button>
        )}
      </div>
      {!canEdit && (
        <p className="text-muted" style={{ fontSize: 12, margin: "6px 0 0" }}>
          A website becomes eligible for automatic re-checking again after this interval passes. Only an Admin can change it.
        </p>
      )}
      {canEdit && expanded && (
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
          <select
            value={selected ?? currentMinutes ?? 180}
            onChange={(e) => setSelected(Number(e.target.value))}
            className="search-input"
            style={{ minWidth: 160 }}
          >
            {INTERVAL_OPTIONS.map((opt) => <option key={opt.minutes} value={opt.minutes}>{opt.label}</option>)}
          </select>
          <button
            className="btn-primary"
            disabled={saveMutation.isPending || selected == null || selected === currentMinutes}
            onClick={() => selected != null && saveMutation.mutate(selected)}
          >
            {saveMutation.isPending ? "Saving…" : "Save Interval"}
          </button>
          <span className="text-muted" style={{ fontSize: 11.5 }}>
            Applies to the automatic schedule only -- "Start Re-Resolution" and "Check Now" always run immediately.
          </span>
        </div>
      )}
      {saveMessage && <p style={{ fontSize: 12, margin: "8px 0 0", color: "var(--success)" }}>{saveMessage}</p>}
    </div>
  );
}

type ActiveView = "total" | "due" | "unavailable" | "recovered" | "failed" | null;

export default function ReverificationPage() {
  const { user } = useAuth();
  const { data, isPending, error, refetch } = useReverification();
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [activeView, setActiveView] = useState<ActiveView>(null);
  const [checkingTargetId, setCheckingTargetId] = useState<string | null>(null);
  // Only one row is expanded at a time -- keeps the page readable with
  // hundreds of websites, and means only one history request is ever in
  // flight.
  const [expandedTargetId, setExpandedTargetId] = useState<string | null>(null);
  const [checkResultMessage, setCheckResultMessage] = useState<string | null>(null);

  const canStart = user?.role === "admin"; // backend restricts this to require_admin, not M-Admin
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState<string | null>(null);

  async function handleExportHistory() {
    setIsExporting(true);
    setExportError(null);
    try {
      const { history, summary } = await apiGet<{ history: HistoryExportRow[]; summary: HistoryExportSummary }>(
        "/reverification/history-export",
      );
      const workbook = XLSX.utils.book_new();
      // "History" first -- the append-only audit trail, one row per
      // recorded check, never overwritten -- and "Summary" second, so
      // opening the file lands on the actual data, not just the totals.
      XLSX.utils.book_append_sheet(workbook, XLSX.utils.json_to_sheet(buildHistoryRows(history)), "History");
      XLSX.utils.book_append_sheet(workbook, XLSX.utils.json_to_sheet(buildSummaryRows(summary)), "Summary");
      XLSX.writeFile(workbook, `re-resolution-history-${new Date().toISOString().slice(0, 10)}.xlsx`);
    } catch (err) {
      setExportError(err instanceof Error ? err.message : "Export failed.");
    } finally {
      setIsExporting(false);
    }
  }

  const startMutation = useMutation({
    mutationFn: () => apiPost<{ id: string; status: string }>("/reverification/start"),
    onSuccess: () => {
      // Refetch job status right away so the in-progress indicator shows
      // immediately rather than waiting for the next poll interval.
      queryClient.invalidateQueries({ queryKey: ["reverification-job-status"] });
    },
  });

  // "Check Now" -- checks exactly one website immediately, independent of
  // the full-batch job/progress system above. Reuses the exact same
  // POST /reverification/{id}/recheck the existing Admin recheck action
  // already called; this is not a second checking implementation.
  const checkNowMutation = useMutation({
    mutationFn: (targetId: string) =>
      apiPost<{ status: string; recovered: boolean; previous_status: string | null; new_status: string; error?: string }>(
        `/reverification/${targetId}/recheck`,
      ),
    onMutate: (targetId: string) => setCheckingTargetId(targetId),
    onSuccess: (result) => {
      if (result.status === "error") {
        setCheckResultMessage(result.error ?? "Check failed.");
      } else {
        const from = (result.previous_status ?? "unchecked").replace("_", " ");
        const to = result.new_status.replace("_", " ");
        setCheckResultMessage(
          result.recovered
            ? `Recovered -- ${from} → ${to}.`
            : `Checked -- ${from} → ${to}.`,
        );
        queryClient.invalidateQueries({ queryKey: ["reverification"] });
      }
    },
    onError: (err) => setCheckResultMessage(err instanceof Error ? err.message : "Check failed."),
    onSettled: () => setCheckingTargetId(null),
  });

  // Same query key AppShell's global poller uses -- this page and the
  // shell's completion banner read the exact same job state, never two
  // separate sources of truth.
  const { data: job } = useQuery({
    queryKey: ["reverification-job-status"],
    queryFn: () => apiGet<{
      id: string; status: string; checked_count: number | null; recovered_count: number | null;
      error_count: number | null; monitored_count: number | null; eligible_count: number | null;
      total_targets: number | null; processed_targets: number; current_target_name: string | null;
      available_count: number; not_available_count: number; failed_count: number;
    } | null>("/reverification/job-status"),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 3_000 : false),
  });
  const isScanRunning = job?.status === "running";

  const [lastSeenStatus, setLastSeenStatus] = useState<string | null>(null);
  useEffect(() => {
    if (!job) return;
    if (lastSeenStatus === "running" && job.status === "completed") {
      // The scan that was running has just completed -- refresh the
      // actual re-verification list now, not before.
      queryClient.invalidateQueries({ queryKey: ["reverification"] });
    }
    if (job.status !== lastSeenStatus) setLastSeenStatus(job.status);
  }, [job, lastSeenStatus, queryClient]);

  if (isPending) return <LoadingState label="Loading re-verification data…" />;
  if (error) return <ErrorState title="Unable to load Re-Resolution data" onRetry={() => refetch()} />;
  if (!data) return <ErrorState title="No data returned" body="This is unexpected — please report it." />;

  const { items, summary, recovered_today_details } = data;
  const now = new Date().toISOString();

  const filteredItems = items.filter((item) => {
    if (activeView === "due") return item.recheck_enabled && item.next_check_at && item.next_check_at <= now;
    if (activeView === "unavailable") return item.current_status === "not_available";
    if (activeView === "failed") return item.current_status === "unknown";
    return true; // "total" or null
  });

  const progressPct = job?.total_targets ? Math.min(100, Math.round((job.processed_targets / job.total_targets) * 100)) : 0;

  return (
    <div className="page">
      <PageHeader
        icon={<RefreshCw size={22} />}
        title="Re-Resolution"
        subtitle="Automated health monitoring for Website indicators marked Not Available or Pending."
        actions={canStart && (
          <>
            <button
              className="btn-secondary"
              onClick={handleExportHistory}
              disabled={isExporting}
              title="Downloads the complete, never-overwritten verification history as an Excel file with a Summary sheet."
            >
              <Download size={13} />
              {isExporting ? "Exporting…" : "Export History"}
            </button>
            <button
              className="btn-primary"
              onClick={() => startMutation.mutate()}
              disabled={startMutation.isPending || isScanRunning}
              title={isScanRunning ? "A scan is already running -- wait for it to finish before starting another." : "Runs immediately, regardless of the automatic re-check interval."}
            >
              <Play size={13} />
              {isScanRunning ? "Scan Running…" : startMutation.isPending ? "Starting…" : "Start Re-Resolution"}
            </button>
          </>
        )}
      />
      {exportError && <div className="alert alert-error"><span className="alert-body">{exportError}</span></div>}

      <ReverificationSettingsPanel canEdit={canStart} />

      {isScanRunning && job && (
        <div className="alert alert-info" style={{ display: "block" }}>
          <div style={{ display: "flex", alignItems: "center", gap: 7, marginBottom: 4 }}>
            <RefreshCw size={13} style={{ animation: "spin 1.4s linear infinite" }} />
            Re-Resolution Scan in progress — you can safely navigate to other pages; this continues in the background.
          </div>
          {job.total_targets ? (
            <>
              <div className="scan-progress-bar">
                <div className="scan-progress-fill" style={{ width: `${progressPct}%` }} />
              </div>
              <div style={{ fontSize: 12.5, marginBottom: 6 }}>
                Checking {job.processed_targets} of {job.total_targets} ({progressPct}%)
                {job.current_target_name && <> — current target: <span className="mono">{job.current_target_name}</span></>}
              </div>
              <div className="scan-stat-row">
                <span className="scan-stat"><span className="scan-stat-dot" style={{ background: "var(--success)" }} />Available {job.available_count}</span>
                <span className="scan-stat"><span className="scan-stat-dot" style={{ background: "var(--danger)" }} />Not Available {job.not_available_count}</span>
                <span className="scan-stat"><span className="scan-stat-dot" style={{ background: "var(--text-faint)" }} />Failed {job.failed_count}</span>
              </div>
            </>
          ) : (
            <div style={{ fontSize: 12.5 }}>Starting…</div>
          )}
        </div>
      )}
      {job && job.status === "completed" && lastSeenStatus === "completed" && startMutation.isSuccess && (
        <div className="alert alert-success">
          <CheckCircle2 size={15} />
          <span className="alert-body">
            Verification Complete — Checked: {job.checked_count ?? 0} · Available: {job.available_count} ·
            Not Available: {job.not_available_count} · Recovered: {job.recovered_count ?? 0}
            {job.error_count ? ` · Failed: ${job.error_count}` : ""}
          </span>
        </div>
      )}
      {checkResultMessage && (
        <div className="alert alert-info">
          <Zap size={14} />
          <span className="alert-body">{checkResultMessage}</span>
          <button className="icon-btn" onClick={() => setCheckResultMessage(null)} title="Dismiss" aria-label="Dismiss">
            <X size={13} />
          </button>
        </div>
      )}

      <div className="metric-grid">
        <MetricCard label="Total Under Re-Resolution" value={summary.total_monitored} onClick={() => setActiveView(activeView === "total" ? null : "total")} />
        <MetricCard label="Due for Check" value={summary.due_for_checking} accent="warning" onClick={() => setActiveView(activeView === "due" ? null : "due")} />
        <MetricCard label="Still Unavailable" value={summary.still_unavailable} accent="danger" onClick={() => setActiveView(activeView === "unavailable" ? null : "unavailable")} />
        <MetricCard label="Recovered Today" value={summary.recovered_today} accent="success" onClick={() => setActiveView(activeView === "recovered" ? null : "recovered")} />
        <MetricCard label="Failed Checks" value={summary.failed_checks} onClick={() => setActiveView(activeView === "failed" ? null : "failed")} />
      </div>

      {activeView === "recovered" ? (
        <section>
          <div className="page-header-row">
            <h2 className="section-heading">Recovered Today ({recovered_today_details.length})</h2>
            <button className="link-button" onClick={() => setActiveView(null)}>← Back to All</button>
          </div>
          {recovered_today_details.length === 0 ? (
            <EmptyState title="No websites recovered today." />
          ) : (
            recovered_today_details.map((r) => (
              <div key={r.target_id} className="recovered-card">
                <div className="recovered-main">
                  <strong>{r.target_name}</strong>
                  <span className="text-muted">
                    {" "}Previous: {(r.previous_status ?? "—").replace("_", " ")} → Current: Available
                  </span>
                </div>
                <div className="recovered-meta">
                  <span>Recovered: {new Date(r.recovered_at).toLocaleString()}</span>
                  <span>Report: {r.has_report ? "Completed" : "Not yet linked"}</span>
                  <button className="link-button" onClick={() => navigate(`/complaints/${r.complaint_id}`)}>
                    Open Complaint ({r.complaint_number})
                  </button>
                </div>
              </div>
            ))
          )}
        </section>
      ) : (
        <section>
          {activeView && (
            <div className="page-header-row">
              <span>Showing: <strong>{activeView.replace("_", " ")}</strong></span>
              <button className="link-button" onClick={() => setActiveView(null)}><X size={12} /> Clear</button>
            </div>
          )}
          {filteredItems.length === 0 ? (
            <EmptyState title="No indicators match." />
          ) : (
            <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Indicator</th><th>Complaint</th><th>Previous Status</th><th>Current Status</th><th>Last Checked</th><th>Next Check</th><th>Interval</th><th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {filteredItems.map((item) => (
                  <Fragment key={item.target_id}>
                  <tr>
                    <td className="mono">{item.target_name}</td>
                    <td>
                      <button className="link-button" onClick={() => navigate(`/complaints/${item.complaint_id}`)}>
                        {item.complaint_number}
                      </button>
                    </td>
                    <td>
                      {item.previous_status ? <StatusBadge status={item.previous_status} /> : <span className="text-faint" title="This Work Item has never been checked yet.">Not yet checked</span>}
                    </td>
                    <td><StatusBadge status={item.current_status ?? "unknown"} /></td>
                    <td>{item.last_checked_at ? new Date(item.last_checked_at).toLocaleString() : "—"}</td>
                    <td>{item.next_check_at ? new Date(item.next_check_at).toLocaleString() : "—"}</td>
                    <td>{item.check_interval_minutes != null ? formatIntervalMinutes(item.check_interval_minutes) : "—"}</td>
                    <td>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        {canStart && (
                          <button
                            className="chip-btn"
                            disabled={checkingTargetId === item.target_id}
                            onClick={() => checkNowMutation.mutate(item.target_id)}
                            title="Checks only this website, right now -- does not start the full batch scan."
                          >
                            <Zap size={11} /> {checkingTargetId === item.target_id ? "Checking…" : "Check Now"}
                          </button>
                        )}
                        <button
                          className="chip-btn"
                          onClick={() => setExpandedTargetId((prev) => (prev === item.target_id ? null : item.target_id))}
                          title="Show the last 10 checks recorded for this website"
                        >
                          <History size={11} /> {expandedTargetId === item.target_id ? "Hide History" : "History"}
                        </button>
                      </div>
                    </td>
                  </tr>
                  {expandedTargetId === item.target_id && (
                    <CheckHistoryRow targetId={item.target_id} colSpan={8} />
                  )}
                  </Fragment>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
