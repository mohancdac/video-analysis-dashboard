import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { CalendarDays, Download, UploadCloud, ExternalLink, FileText } from "lucide-react";
import { apiGet, apiGetBlob, apiPost, viewDailyReport } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { localDateIso } from "../utils/date";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { StatusBadge } from "../components/ui/Badges";
import { TargetLink } from "../components/ui/ExternalLink";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { DailyReportSubmission, DailyReportLinkedWorkItem } from "../types/dailyReport";

function todayIso(): string {
  return localDateIso();
}

const REPORT_SOURCE_LABELS: Record<string, string> = {
  analyst_submission: "Analyst Submission",
  telegram_scraper: "Telegram Scraper",
  web_scraper: "Web Scraper",
  web_investigator: "Web Investigator",
};

function statusOf(s: DailyReportSubmission): { download: string; ingestion: string } {
  const download = s.download_status === "ingested" || s.download_status === "already_current" ? "completed"
    : s.download_status === "failed" ? "not_available"
    // Kept distinct from plain "pending" (as "in_progress") -- the
    // original also excluded a needs-manual-review download from the
    // Pending tally below, counting only a genuinely-pending download
    // there; collapsing the two would have silently changed that count.
    : s.download_status === "needs_manual_review" ? "in_progress"
    : "pending";
  const ingestion = s.report_document_id ? "completed"
    : s.error_message && s.local_file_path ? "not_available"
    : s.needs_ingestion ? "pending"
    : "unknown";
  return { download, ingestion };
}

interface GroupedSubmission {
  /** report_document_id once ingested; otherwise this row's own
   * report_link_id, since there's no shared identity to group on yet --
   * every submission is its own group until ingestion proves otherwise. */
  groupKey: string;
  primary: DailyReportSubmission;
  /** Other submissions from TODAY'S list that turned out, after
   * ingestion, to be the exact same document (independently submitted
   * more than once) -- folded in here rather than shown as separate
   * rows, same treatment as a WorkItemReport-linked Work Item. */
  duplicateSubmissions: DailyReportSubmission[];
  linkedWorkItems: DailyReportLinkedWorkItem[];
}

/** One card per actual report, never one per Work Item or per submission
 * -- grouped strictly by report_document_id (never report name, URL, or
 * complaint number, per the same rule Complaint Details' own grouping
 * uses). Two different, unrelated ReportLinks that both happen to be
 * mid-submission (report_document_id still null) are never merged --
 * only a shared document identity, known once ingested, is grouped. */
function groupSubmissionsByReport(submissions: DailyReportSubmission[]): GroupedSubmission[] {
  const groups = new Map<string, DailyReportSubmission[]>();
  for (const s of submissions) {
    // A scraper-generated report is always its own row: it has one
    // report for one work item by definition, so it never groups with
    // another row (and must never be merged into an analyst submission).
    const key = s.report_source !== "analyst_submission"
      ? `external:${s.external_job_id}`
      : s.report_document_id ?? `unsubmitted:${s.report_link_id}`;
    const list = groups.get(key);
    if (list) list.push(s); else groups.set(key, [s]);
  }
  return Array.from(groups.entries()).map(([groupKey, group]) => {
    const [primary, ...duplicateSubmissions] = group;
    const linkedFromDuplicates: DailyReportLinkedWorkItem[] = duplicateSubmissions.map((d) => ({
      target_id: d.work_item_id, target_name: d.target_name, complaint_number: d.complaint_number,
    }));
    const seen = new Set<string>();
    const linkedWorkItems = [...primary.linked_work_items, ...linkedFromDuplicates].filter((item) => {
      if (seen.has(item.target_id)) return false;
      seen.add(item.target_id);
      return true;
    });
    return { groupKey, primary, duplicateSubmissions, linkedWorkItems };
  });
}


function RowDownloadIngestActions({ reportLinkId, date }: { reportLinkId: string; date: string }) {
  const queryClient = useQueryClient();

  const downloadMutation = useMutation({
    mutationFn: () => apiPost<{ status: string; error?: string }>(`/daily-reports/${reportLinkId}/download`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["daily-reports", date] }),
  });

  const ingestMutation = useMutation({
    mutationFn: () => apiPost<{ status: string; error?: string }>(`/daily-reports/${reportLinkId}/ingest`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["daily-reports", date] }),
  });

  return (
    <div className="icon-btn-group" style={{ flexWrap: "wrap" }}>
      <button className="chip-btn" disabled={downloadMutation.isPending} onClick={() => downloadMutation.mutate()}>
        <Download size={11} /> {downloadMutation.isPending ? "Downloading…" : "Download"}
      </button>
      <button className="chip-btn" disabled={ingestMutation.isPending} onClick={() => ingestMutation.mutate()}>
        <UploadCloud size={11} /> {ingestMutation.isPending ? "Ingesting…" : "Ingest"}
      </button>
      {downloadMutation.data && <span className="text-muted" style={{ fontSize: 11 }}>{downloadMutation.data.status}</span>}
      {ingestMutation.data && <span className="text-muted" style={{ fontSize: 11 }}>{ingestMutation.data.status}</span>}
      {downloadMutation.isError && <span style={{ color: "var(--danger)", fontSize: 11 }}>{String(downloadMutation.error)}</span>}
      {ingestMutation.isError && <span style={{ color: "var(--danger)", fontSize: 11 }}>{String(ingestMutation.error)}</span>}
    </div>
  );
}

export default function DailyReportsPage() {
  const { user } = useAuth();
  const [date, setDate] = useState(todayIso());
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [bulkMessage, setBulkMessage] = useState<string | null>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const isToday = date === todayIso();

  const { data, isPending, error, refetch } = useQuery({
    queryKey: ["daily-reports", date],
    queryFn: () => apiGet<DailyReportSubmission[]>("/daily-reports", { date }),
    // Poll while a bulk operation may be running in the background --
    // each report's own status commits independently as it finishes, so
    // this is how progress becomes visible without a dedicated WebSocket.
    refetchInterval: 5_000,
  });

  const downloadAllMutation = useMutation({
    mutationFn: () => apiPost<{ queued: number }>("/daily-reports/download-all", undefined, { date }),
    onSuccess: (result) => {
      setBulkMessage(`${result.queued} report(s) queued for download. This list refreshes automatically as each one completes.`);
      queryClient.invalidateQueries({ queryKey: ["daily-reports", date] });
    },
  });

  const ingestAllMutation = useMutation({
    mutationFn: () => apiPost<{ queued: number }>("/daily-reports/ingest-all", undefined, { date }),
    onSuccess: (result) => {
      setBulkMessage(`${result.queued} report(s) queued for ingestion. This list refreshes automatically as each one completes.`);
      queryClient.invalidateQueries({ queryKey: ["daily-reports", date] });
    },
  });

  async function handleDownloadExternal(s: DailyReportSubmission) {
    setOpenError(null);
    if (!s.external_job_id) {
      setOpenError("This report has no download reference.");
      return;
    }
    try {
      // Downloads from the external-jobs route -- a different endpoint
      // from an analyst submission's, because these are files a service
      // produced rather than Google Docs the app fetched and ingested.
      const blob = await apiGetBlob(`/external-jobs/${s.external_job_id}/download`);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = s.report_file_name || "report.docx";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : "Failed to download report.");
    }
  }

  async function handleOpenReport(reportLinkId: string) {
    setOpeningId(reportLinkId);
    setOpenError(null);
    try {
      await viewDailyReport(reportLinkId);
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : "Failed to open report.");
    } finally {
      setOpeningId(null);
    }
  }

  const submissions = data ?? [];
  const groupedSubmissions = groupSubmissionsByReport(submissions);

  // Today's Activity -- tallied over deduplicated REPORTS, not raw
  // submission rows, so a report independently submitted twice (or
  // linked to extra Work Items) is still counted once, matching the
  // same "Reports = 1, not 4" rule Complaint Details' own counts follow.
  const activity = groupedSubmissions.reduce(
    (acc, g) => {
      const { download, ingestion } = statusOf(g.primary);
      acc.found += 1;
      if (download === "completed") acc.downloaded += 1;
      if (download === "not_available") acc.downloadFailed += 1;
      if (ingestion === "completed") acc.ingested += 1;
      if (ingestion === "not_available") acc.ingestFailed += 1;
      if (download === "pending" || ingestion === "pending") acc.pending += 1;
      return acc;
    },
    { found: 0, downloaded: 0, downloadFailed: 0, ingested: 0, ingestFailed: 0, pending: 0 },
  );

  const [expandedGroupKey, setExpandedGroupKey] = useState<string | null>(null);

  return (
    <div className="page">
      <PageHeader icon={<CalendarDays size={22} />} title="Daily Reports" />

      <div className="filter-bar">
        <label className="filter-label" style={{ display: "flex", alignItems: "center", gap: 8 }}>
          Date
          <input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="search-input" style={{ minWidth: 0 }} />
        </label>
        {user?.role === "admin" && (
          <>
            <button className="btn-primary" disabled={downloadAllMutation.isPending} onClick={() => downloadAllMutation.mutate()}>
              <Download size={13} /> {downloadAllMutation.isPending ? "Queuing…" : "Download All"}
            </button>
            <button className="btn-secondary" disabled={ingestAllMutation.isPending} onClick={() => ingestAllMutation.mutate()}>
              <UploadCloud size={13} /> {ingestAllMutation.isPending ? "Queuing…" : "Ingest All"}
            </button>
          </>
        )}
      </div>

      {bulkMessage && <div className="alert alert-info"><span className="alert-body">{bulkMessage}</span></div>}
      {(downloadAllMutation.isError || ingestAllMutation.isError) && (
        <div className="alert alert-error"><span className="alert-body">{String(downloadAllMutation.error ?? ingestAllMutation.error)}</span></div>
      )}

      <h2 className="section-heading">{isToday ? "Today's Activity" : `Activity for ${date}`}</h2>
      <div className="metric-grid" style={{ marginBottom: 20 }}>
        <MetricCard label="Reports Found" value={activity.found} />
        <MetricCard label="Downloaded" value={activity.downloaded} accent="success" />
        <MetricCard label="Download Failed" value={activity.downloadFailed} accent="danger" />
        <MetricCard label="Ingested" value={activity.ingested} accent="success" />
        <MetricCard label="Ingestion Failed" value={activity.ingestFailed} accent="danger" />
        <MetricCard label="Pending" value={activity.pending} accent="warning" />
      </div>

      {error && <ErrorState title="Unable to load Daily Reports" body="We couldn't retrieve reports for this date right now." onRetry={() => refetch()} />}
      {openError && <div className="alert alert-error"><span className="alert-body">{openError}</span></div>}
      {isPending && <LoadingState label="Loading…" />}

      {!isPending && !error && submissions.length === 0 && (
        <EmptyState
          icon={<CalendarDays size={19} />}
          title="No reports found"
          body="There are no reports submitted for this date."
          action={!isToday ? <button className="btn-secondary" onClick={() => setDate(todayIso())}>Choose today</button> : undefined}
        />
      )}

      {submissions.length > 0 && (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Time</th><th>Analyst</th><th>Complaint</th><th>Platform</th><th>Work Item / Target</th><th>Report</th>
              <th>Download</th><th>Ingestion</th><th>Error/Remarks</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {groupedSubmissions.map((g) => {
              const s = g.primary;
              const { download, ingestion } = statusOf(s);
              return (
                <>
                <tr key={g.groupKey}>
                  <td>{s.time ? new Date(s.time).toLocaleTimeString() : "—"}</td>
                  <td>{s.analyst ?? "—"}</td>
                  <td>
                    <button className="link-button" onClick={() => navigate(`/complaints/${s.complaint_id}`)}>
                      {s.complaint_number}
                    </button>
                  </td>
                  <td><span className="platform-tag">{s.platform}</span></td>
                  <td className="table-cell-truncate">
                    <TargetLink url={s.target_url} platform={s.platform} fallbackLabel={s.target_name} />
                    {g.linkedWorkItems.length > 0 && (
                      <button
                        className="link-button" style={{ display: "block", fontSize: 11, marginTop: 2 }}
                        onClick={() => setExpandedGroupKey((k) => (k === g.groupKey ? null : g.groupKey))}
                      >
                        + {g.linkedWorkItems.length} linked Work Item{g.linkedWorkItems.length === 1 ? "" : "s"}
                        {expandedGroupKey === g.groupKey ? " ▲" : " ▼"}
                      </button>
                    )}
                  </td>
                  <td>
                    <div className="text-faint" style={{ fontSize: 10.5, marginBottom: 2 }}>
                      {REPORT_SOURCE_LABELS[s.report_source] ?? s.report_source}
                    </div>
                    {s.google_doc_url ? (
                      <a href={s.google_doc_url} target="_blank" rel="noopener noreferrer" className="report-btn">
                        <FileText size={11} /> View Report
                      </a>
                    ) : s.report_source !== "analyst_submission" ? (
                      <span className="text-muted" style={{ fontSize: 12 }}>{s.report_file_name || "Generated report"}</span>
                    ) : (
                      <span className="text-faint">No report</span>
                    )}
                  </td>
                  <td><StatusBadge status={download} /></td>
                  <td><StatusBadge status={ingestion} /></td>
                  <td className="text-muted" style={{ fontSize: 12 }}>{s.error_message ?? "—"}</td>
                  <td>
                    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                      {s.report_source !== "analyst_submission" ? (
                        /* A scraper report is already a finished file the
                           service produced -- there is nothing to open in
                           Google Docs and nothing to download-then-ingest,
                           so it gets one direct download and no ingest
                           actions (which would do nothing here). */
                        <button
                          className="report-btn"
                          onClick={() => handleDownloadExternal(s)}
                        >
                          <Download size={12} /> {s.report_file_name || "Download"}
                        </button>
                      ) : (
                        <>
                          <button
                            className="link-button"
                            disabled={openingId === s.report_link_id}
                            onClick={() => handleOpenReport(s.report_link_id!)}
                          >
                            <ExternalLink size={12} /> {openingId === s.report_link_id ? "Opening…" : "Open"}
                          </button>
                          {/* Download/Ingest act on THIS ONE report_link_id only --
                              the primary submission's own file. Every linked or
                              duplicate-submitted Work Item shares this same
                              report once ingested; none of them get their own
                              Download/Ingest trigger, so the underlying file is
                              never fetched or processed more than once. */}
                          <RowDownloadIngestActions reportLinkId={s.report_link_id!} date={date} />
                        </>
                      )}
                    </div>
                  </td>
                </tr>
                {expandedGroupKey === g.groupKey && (
                  <tr key={`${g.groupKey}-linked`}>
                    <td colSpan={10} style={{ background: "var(--bg-subtle, #f7f8fa)" }}>
                      <div style={{ padding: "8px 12px", fontSize: 12.5 }}>
                        <strong>Same report, linked from:</strong>
                        <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                          {g.linkedWorkItems.map((item) => (
                            <li key={item.target_id}>
                              {item.target_name} — Complaint {item.complaint_number}
                            </li>
                          ))}
                        </ul>
                      </div>
                    </td>
                  </tr>
                )}
                </>
              );
            })}
          </tbody>
        </table>
        </div>
      )}
    </div>
  );
}
