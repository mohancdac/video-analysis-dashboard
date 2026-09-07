import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import {
  LayoutDashboard, CheckCircle2, Clock, AlertTriangle, Copy, ClipboardList, Layers, ChevronRight,
  Activity, Users, FileText, RefreshCw, UserCheck,
} from "lucide-react";
import { apiGet } from "../api/client";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { LoadingState, ErrorState, EmptyState } from "../components/ui/States";
import { platformMeta } from "../components/ui/Badges";
import { TargetLink } from "../components/ui/ExternalLink";
import { formatIntervalMinutes } from "../utils/date";
import type { ReverificationResponse, ReverificationJobStatus } from "../types/reverification";

interface AnalystActivityRow {
  user_id: string;
  username: string;
  full_name: string;
  active_complaints: number;
  active_work_items: number;
  completed_today: number;
  pending: number;
  oldest_pending_duration: string | null;
  last_activity_at: string | null;
}

interface OverduePendingRow {
  target_id: string;
  complaint_id: string;
  complaint_number: string | null;
  platform: string;
  target_name: string;
  target_url: string | null;
  assigned_to_name: string | null;
  status: string;
  age_hours: number;
  age_duration: string;
  last_updated: string | null;
}

interface DashboardSummary {
  total_complaints: number;
  complaint_overview?: {
    total_complaints: number;
    duplicate_complaints: number;
    fully_completed: number;
    partially_completed: number;
    pending_in_progress: number;
    not_available: number;
  };
  work_item_overview?: {
    total_work_items: number;
    duplicates: number;
    completed: number;
    not_available: number;
    pending: number;
    unassigned: number;
  };
  platform_complaints?: Record<string, number>;
  work_items_needing_attention?: Record<string, number>;
  todays_activity?: {
    assigned: number;
    completed: number;
    reports_submitted: number;
    investigations_updated: number;
    reverification_completed: number;
  };
  analyst_activity?: AnalystActivityRow[];
  overdue_pending?: OverduePendingRow[];
}

function useDashboardSummary() {
  return useQuery({
    queryKey: ["dashboard-summary"],
    queryFn: () => apiGet<DashboardSummary>("/dashboard/summary"),
    staleTime: 20_000, // matches the Streamlit cache TTL -- same freshness tradeoff, done the React way
    refetchInterval: 30_000, // auto-refresh so the Dashboard updates on its own, not only on manual navigation
    refetchIntervalInBackground: false, // don't burn requests while the tab isn't visible
  });
}

function timeAgo(iso: string | null): string {
  if (!iso) return "—";
  const diffMs = Date.now() - new Date(iso).getTime();
  const minutes = Math.floor(diffMs / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

/** "Currently running" for a live scan (manual or automatic -- this
 * panel has no idea which and doesn't need to); otherwise the outcome of
 * whatever the last one was, since there's always a most-recent job once
 * any scan has ever run. */
function reverificationStateLabel(job: ReverificationJobStatus | null | undefined): string {
  if (job === undefined) return "—";
  if (job === null) return "Idle — no scan has run yet";
  if (job.status === "running") return "Running now…";
  if (job.status === "failed") return "Idle (last scan failed)";
  if (job.status === "interrupted") return "Idle (last scan was interrupted by a restart)";
  return "Idle (last scan completed)";
}

export default function DashboardPage() {
  const { data, isPending, error, refetch } = useDashboardSummary();
  const navigate = useNavigate();

  // Same query keys AppShell's global poller and the Re-Resolution page
  // itself already use -- React Query dedupes these into one shared
  // in-flight request/cache entry rather than three separate pollers,
  // and all three surfaces stay in sync off the exact same backend state.
  const { data: reverifData } = useQuery({
    queryKey: ["reverification"],
    queryFn: () => apiGet<ReverificationResponse>("/reverification"),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
  const { data: reverifJob } = useQuery({
    queryKey: ["reverification-job-status"],
    queryFn: () => apiGet<ReverificationJobStatus | null>("/reverification/job-status"),
    refetchInterval: (q) => (q.state.data?.status === "running" ? 5_000 : 30_000),
    refetchIntervalInBackground: false,
  });
  const { data: reverifSettings } = useQuery({
    queryKey: ["reverification-settings"],
    queryFn: () => apiGet<{ default_interval_minutes: number }>("/reverification/settings"),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
  const reverifSummary = reverifData?.summary;

  // Clicking a card is a client-side route change with a query param --
  // React Router updates the URL and remounts only the Complaints route's
  // content. The sidebar, this Dashboard's own query cache, and the rest
  // of the app shell are completely untouched.
  function goToComplaints(params: Record<string, string>) {
    const search = new URLSearchParams(params).toString();
    navigate(`/complaints?${search}`);
  }

  if (isPending) return <LoadingState label="Loading dashboard…" />;
  if (error) return <ErrorState title="Unable to load dashboard" body="We couldn't retrieve the dashboard summary right now." onRetry={() => refetch()} />;

  const overview = data?.complaint_overview;
  const workItemOverview = data?.work_item_overview;
  const platforms = data?.platform_complaints ?? {};
  const todaysActivity = data?.todays_activity;
  const analystActivity = data?.analyst_activity ?? [];
  const overduePending = data?.overdue_pending ?? [];

  return (
    <div className="page">
      <PageHeader
        icon={<LayoutDashboard size={22} />}
        title="Dashboard"
        subtitle="Organization-wide snapshot of every complaint and investigation target."
      />

      <h2 className="section-heading"><ClipboardList size={15} /> Complaint Overview</h2>
      <div className="metric-grid">
        <MetricCard label="Total Complaints" value={overview?.total_complaints ?? 0} onClick={() => goToComplaints({})} />
        <MetricCard
          label="Fully Completed" value={overview?.fully_completed ?? 0} accent="success"
          icon={<CheckCircle2 size={13} />}
          onClick={() => goToComplaints({ dashboard_category: "fully_completed" })}
        />
        <MetricCard
          label="Partially Completed" value={overview?.partially_completed ?? 0} accent="warning"
          icon={<Clock size={13} />}
          onClick={() => goToComplaints({ dashboard_category: "partially_completed" })}
        />
        <MetricCard
          label="Pending / In Progress" value={overview?.pending_in_progress ?? 0}
          icon={<Clock size={13} />}
          onClick={() => goToComplaints({ dashboard_category: "pending_in_progress" })}
        />
        <MetricCard
          label="Not Available" value={overview?.not_available ?? 0} accent="danger"
          icon={<AlertTriangle size={13} />}
          onClick={() => goToComplaints({ dashboard_category: "not_available" })}
        />
        <MetricCard
          label="Duplicate Complaints" value={overview?.duplicate_complaints ?? 0}
          icon={<Copy size={13} />}
          onClick={() => goToComplaints({ dashboard_category: "duplicate_complaints" })}
        />
      </div>

      <h2 className="section-heading"><Layers size={15} /> Work Item Overview</h2>
      <div className="metric-grid">
        <MetricCard label="Total Work Items" value={workItemOverview?.total_work_items ?? 0} />
        <MetricCard label="Duplicate Work Items" value={workItemOverview?.duplicates ?? 0} icon={<Copy size={13} />} />
      </div>

      <h2 className="section-heading">Platform-wise Work Items</h2>
      <div className="platform-grid">
        {Object.entries(platforms).map(([platform, count]) => {
          const meta = platformMeta(platform);
          return (
            <button key={platform} className="platform-card" onClick={() => navigate(`/work-items?platform=${platform}`)}>
              <div className="platform-card-icon">{meta.icon}</div>
              <div className="platform-card-body">
                <div className="platform-card-name">{meta.label}</div>
                <div className="platform-card-count">{count}</div>
              </div>
              <ChevronRight size={16} className="platform-card-chevron" />
            </button>
          );
        })}
      </div>

      {todaysActivity && (
        <>
          <h2 className="section-heading"><Activity size={15} /> Today's Activity</h2>
          <div className="metric-grid">
            <MetricCard label="Assigned Today" value={todaysActivity.assigned} />
            <MetricCard label="Completed Today" value={todaysActivity.completed} accent="success" icon={<CheckCircle2 size={13} />} />
            <MetricCard label="Reports Submitted" value={todaysActivity.reports_submitted} icon={<FileText size={13} />} />
            <MetricCard label="Investigations Updated" value={todaysActivity.investigations_updated} />
            <MetricCard label="Re-Resolution Completed" value={todaysActivity.reverification_completed} icon={<RefreshCw size={13} />} />
          </div>
        </>
      )}

      <div className="page-header-row">
        <h2 className="section-heading"><RefreshCw size={15} /> Re-Resolution</h2>
        <button className="link-button" onClick={() => navigate("/reverification")}>Open Re-Resolution →</button>
      </div>
      <div className="metric-grid">
        <MetricCard label="Total Under Re-Resolution" value={reverifSummary?.total_monitored ?? "—"} onClick={() => navigate("/reverification")} />
        <MetricCard label="Not Available" value={reverifSummary?.still_unavailable ?? "—"} accent="danger" icon={<AlertTriangle size={13} />} />
        <MetricCard label="Recovered Today" value={reverifSummary?.recovered_today ?? "—"} accent="success" icon={<CheckCircle2 size={13} />} />
        <MetricCard label="Failed Checks" value={reverifSummary?.failed_checks ?? "—"} />
      </div>
      <div className="state-block" style={{ padding: "12px 16px", alignItems: "flex-start", textAlign: "left", marginBottom: 18, fontSize: 12.5 }}>
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px 22px" }}>
          <span><strong>State:</strong> {reverificationStateLabel(reverifJob)}</span>
          <span><strong>Last Checked:</strong> {reverifSummary?.last_checked_at ? new Date(reverifSummary.last_checked_at).toLocaleString() : "—"}</span>
          <span><strong>Next Scheduled Check:</strong> {reverifSummary?.next_check_at ? new Date(reverifSummary.next_check_at).toLocaleString() : "—"}</span>
          <span><strong>Interval:</strong> {reverifSettings ? formatIntervalMinutes(reverifSettings.default_interval_minutes) : "—"}</span>
        </div>
      </div>

      <h2 className="section-heading"><Users size={15} /> Analyst Activity Monitor</h2>
      {analystActivity.length === 0 ? (
        <EmptyState icon={<UserCheck size={19} />} title="No active analysts with assigned work." />
      ) : (
        <div className="table-scroll">
        <table className="data-table" style={{ marginBottom: 8 }}>
          <thead>
            <tr>
              <th>Analyst</th><th>Active Complaints</th><th>Active Work Items</th><th>Completed Today</th>
              <th>Pending</th><th>Oldest Pending</th><th>Last Activity</th>
            </tr>
          </thead>
          <tbody>
            {analystActivity.map((a) => (
              <tr key={a.user_id}>
                <td style={{ fontWeight: 600 }}>{a.full_name}</td>
                <td>{a.active_complaints}</td>
                <td>{a.active_work_items}</td>
                <td>{a.completed_today}</td>
                <td>{a.pending}</td>
                <td>{a.oldest_pending_duration ?? "—"}</td>
                <td className="text-muted">{timeAgo(a.last_activity_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}

      <h2 className="section-heading"><AlertTriangle size={15} style={{ color: "var(--danger)" }} /> Pending &gt; 24 Hours</h2>
      {overduePending.length === 0 ? (
        <EmptyState icon={<CheckCircle2 size={19} />} title="Nothing pending over 24 hours." body="Every active Work Item is within its expected turnaround." />
      ) : (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Complaint #</th><th>Platform</th><th>Target</th><th>Analyst</th><th>Status</th><th>Age</th><th>Last Updated</th>
            </tr>
          </thead>
          <tbody>
            {overduePending.map((row) => (
              <tr key={row.target_id} className="clickable-row" onClick={() => navigate(`/complaints/${row.complaint_id}`)}>
                <td className="mono">{row.complaint_number ?? "—"}</td>
                <td><span className="platform-tag">{platformMeta(row.platform).label}</span></td>
                <td className="table-cell-truncate"><TargetLink url={row.target_url} platform={row.platform} fallbackLabel={row.target_name} /></td>
                <td>{row.assigned_to_name ?? <span className="text-muted">Unassigned</span>}</td>
                <td style={{ textTransform: "capitalize" }}>{row.status.replace("_", " ")}</td>
                <td>
                  <span style={{ color: row.age_hours >= 48 ? "var(--danger)" : "var(--warning)", fontWeight: 700, display: "inline-flex", alignItems: "center", gap: 4 }}>
                    <AlertTriangle size={11} /> {row.age_duration}
                  </span>
                </td>
                <td className="text-muted">{timeAgo(row.last_updated)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </div>
  );
}
