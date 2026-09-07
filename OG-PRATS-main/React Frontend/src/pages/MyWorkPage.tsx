import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Briefcase, ChevronRight, FolderKanban, CalendarClock, CheckCircle2, FileText } from "lucide-react";
import { apiGet } from "../api/client";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { PriorityBadge, StatusBadge } from "../components/ui/Badges";
import { TargetLink } from "../components/ui/ExternalLink";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import { localDateIso } from "../utils/date";

interface MyComplaintSummary {
  complaint_id: string;
  complaint_number: string | null;
  complaint_status: string | null;
  priority: string | null;
  total_work_items: number;
  completed: number;
  pending: number;
  not_available: number;
  duplicate: number;
  last_updated: string | null;
}

interface WorkItemBrief {
  target_id: string;
  complaint_id: string | null;
  complaint_number: string | null;
  platform: string;
  target_name: string;
  target_url: string | null;
  status: string;
  assigned_at: string | null;
  updated_at: string;
  report_date: string | null;
  report_document_id: string | null;
  report_name: string | null;
  /** null = no report yet; "primary" = this Work Item's own submission;
   * "linked" = covered by someone else's report on this complaint. */
  report_relationship: "primary" | "linked" | null;
}

interface MyWorkSummary {
  status_counts: Record<string, number>;
  total_assigned: number;
  recently_completed: WorkItemBrief[];
  my_complaints: MyComplaintSummary[];
  /** Every currently-assigned Work Item, pending and completed alike --
   * grouped by its own assigned_at on this page, never complaint
   * creation date. */
  all_assigned_items: WorkItemBrief[];
}

function reportBadge(item: WorkItemBrief) {
  if (!item.report_relationship) return null;
  return (
    <span className="text-muted" style={{ fontSize: 11.5, display: "inline-flex", alignItems: "center", gap: 4, marginLeft: 8 }}>
      <FileText size={11} />
      {item.report_name ?? "Report"} · {item.report_relationship === "primary" ? "Primary" : "Linked"}
    </span>
  );
}

/** "TODAY — 2 September 2026" / "YESTERDAY — 1 September 2026" / a plain
 * date for anything older -- grouped strictly by each Work Item's OWN
 * assigned_at, never complaint creation date, and only ever built from
 * Work Items still pending (a completed one leaves this grouping
 * entirely, even though its assigned_at is unchanged and still shown
 * elsewhere as historical information). */
function groupPendingByAssignmentDate(items: WorkItemBrief[]): { label: string; dateKey: string; items: WorkItemBrief[] }[] {
  const todayKey = localDateIso();
  const yesterdayKey = localDateIso(new Date(Date.now() - 24 * 60 * 60 * 1000));

  const groups = new Map<string, WorkItemBrief[]>();
  for (const item of items) {
    if (item.status !== "pending") continue;
    const dateKey = item.assigned_at ? item.assigned_at.slice(0, 10) : "unknown";
    const list = groups.get(dateKey);
    if (list) list.push(item); else groups.set(dateKey, [item]);
  }

  return Array.from(groups.entries())
    .sort((a, b) => b[0].localeCompare(a[0])) // newest assignment date first
    .map(([dateKey, groupItems]) => {
      const formatted = dateKey === "unknown" ? "Unknown assignment date" : new Date(dateKey).toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
      const label = dateKey === todayKey ? `Today — ${formatted}` : dateKey === yesterdayKey ? `Yesterday — ${formatted}` : formatted;
      return { label, dateKey, items: groupItems };
    });
}

export default function MyWorkPage() {
  const navigate = useNavigate();
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["my-work"],
    queryFn: () => apiGet<MyWorkSummary>("/dashboard/my-work"),
  });

  if (isLoading) return <LoadingState label="Loading your work…" />;
  if (error) return <ErrorState title="Unable to load your work" body="We couldn't retrieve your assigned Work Items right now." onRetry={() => refetch()} />;
  if (!data) return null;

  const complaints = data.my_complaints ?? [];
  const pendingGroups = groupPendingByAssignmentDate(data.all_assigned_items ?? []);
  const recentlyCompleted = data.recently_completed ?? [];

  return (
    <div className="page">
      <PageHeader icon={<Briefcase size={22} />} title="My Work" subtitle="What you're currently working on, by complaint." />

      <div className="metric-grid">
        <MetricCard label="Total Assigned" value={data.total_assigned} />
        <MetricCard label="Pending" value={data.status_counts.pending ?? 0} accent="warning" />
        <MetricCard label="Completed" value={data.status_counts.completed ?? 0} accent="success" />
        <MetricCard label="Not Available" value={data.status_counts.not_available ?? 0} accent="danger" />
      </div>

      <h2 className="section-heading"><CalendarClock size={15} /> Pending, by Assignment Date</h2>
      {pendingGroups.length === 0 ? (
        <EmptyState icon={<CalendarClock size={19} />} title="Nothing pending." body="Every Work Item assigned to you is completed or not available." />
      ) : (
        pendingGroups.map((group) => (
          <div key={group.dateKey} style={{ marginBottom: 18 }}>
            <div style={{ fontWeight: 700, fontSize: 12.5, color: "var(--text-muted)", textTransform: "uppercase", letterSpacing: 0.3, marginBottom: 6 }}>
              {group.label}
            </div>
            <div className="table-scroll">
              <table className="data-table">
                <thead>
                  <tr><th>Complaint #</th><th>Platform</th><th>Target</th><th>Status</th></tr>
                </thead>
                <tbody>
                  {group.items.map((item) => (
                    <tr key={item.target_id} className="clickable-row" onClick={() => item.complaint_id && navigate(`/complaints/${item.complaint_id}`)}>
                      <td className="mono">{item.complaint_number ?? "—"}</td>
                      <td><span className="platform-tag">{item.platform}</span></td>
                      <td className="table-cell-truncate">
                        <TargetLink url={item.target_url} platform={item.platform} fallbackLabel={item.target_name} />
                        {reportBadge(item)}
                      </td>
                      <td><StatusBadge status={item.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))
      )}

      <h2 className="section-heading"><CheckCircle2 size={15} style={{ color: "var(--success)" }} /> Recently Completed</h2>
      {recentlyCompleted.length === 0 ? (
        <EmptyState icon={<CheckCircle2 size={19} />} title="Nothing completed yet." />
      ) : (
        <div className="table-scroll">
        <table className="data-table" style={{ marginBottom: 24 }}>
          <thead>
            <tr><th>Complaint #</th><th>Platform</th><th>Target</th><th>Status</th><th>Assigned</th></tr>
          </thead>
          <tbody>
            {recentlyCompleted.map((item) => (
              <tr key={item.target_id} className="clickable-row" onClick={() => item.complaint_id && navigate(`/complaints/${item.complaint_id}`)}>
                <td className="mono">{item.complaint_number ?? "—"}</td>
                <td><span className="platform-tag">{item.platform}</span></td>
                <td className="table-cell-truncate">
                  <TargetLink url={item.target_url} platform={item.platform} fallbackLabel={item.target_name} />
                  {reportBadge(item)}
                </td>
                <td><StatusBadge status={item.status} /></td>
                <td className="text-muted" style={{ fontSize: 12 }}>
                  {item.assigned_at ? new Date(item.assigned_at).toLocaleDateString() : "—"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}

      <h2 className="section-heading"><FolderKanban size={15} /> My Complaints</h2>
      {complaints.length === 0 ? (
        <EmptyState icon={<Briefcase size={19} />} title="No complaints currently assigned to you." />
      ) : (
        <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
          {complaints.map((c) => (
            <button
              key={c.complaint_id}
              className="platform-card"
              style={{ width: "100%", alignItems: "flex-start", textAlign: "left", cursor: "pointer" }}
              onClick={() => navigate(`/complaints/${c.complaint_id}`)}
            >
              <div className="platform-card-body" style={{ flex: 1 }}>
                <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 4 }}>
                  <span className="platform-card-name" style={{ fontSize: 15, color: "var(--navy)", fontWeight: 700 }}>
                    Complaint {c.complaint_number ?? "—"}
                  </span>
                  {c.priority && <PriorityBadge priority={c.priority} />}
                </div>
                <div className="text-muted" style={{ fontSize: 12.5, display: "flex", gap: 14, flexWrap: "wrap" }}>
                  <span>{c.total_work_items} work item{c.total_work_items === 1 ? "" : "s"}</span>
                  {c.completed > 0 && <span style={{ color: "var(--success)" }}>{c.completed} completed</span>}
                  {c.pending > 0 && <span style={{ color: "var(--warning)" }}>{c.pending} pending</span>}
                  {c.not_available > 0 && <span style={{ color: "var(--danger)" }}>{c.not_available} not available</span>}
                  {c.duplicate > 0 && <span>{c.duplicate} duplicate</span>}
                </div>
              </div>
              <ChevronRight size={16} className="platform-card-chevron" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
