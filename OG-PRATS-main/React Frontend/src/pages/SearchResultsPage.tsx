import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Search } from "lucide-react";
import { apiGet } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PageHeader } from "../components/ui/MetricCard";
import { StatusBadge, PriorityBadge } from "../components/ui/Badges";
import { TargetLink } from "../components/ui/ExternalLink";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { UniversalSearchResponse } from "../types/search";

const TYPES = [
  { value: "", label: "All" }, { value: "complaints", label: "Complaints" },
  { value: "work_items", label: "Work Items" }, { value: "reports", label: "Reports" }, { value: "users", label: "Analysts" },
];
const PLATFORMS = [{ value: "", label: "All" }, { value: "website", label: "Website" }, { value: "telegram", label: "Telegram" }, { value: "android", label: "Android" }, { value: "ios", label: "iOS" }];
const STATUSES = [{ value: "", label: "All" }, { value: "pending", label: "Pending" }, { value: "completed", label: "Completed" }, { value: "not_available", label: "Not Available" }];
const PRIORITIES = [{ value: "", label: "All" }, { value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" }];

export default function SearchResultsPage() {
  const [searchParams] = useSearchParams();
  const query = searchParams.get("q") ?? "";
  const navigate = useNavigate();
  const { user } = useAuth();

  const [type, setType] = useState("");
  const [platform, setPlatform] = useState("");
  const [status, setStatus] = useState("");
  const [priority, setPriority] = useState("");
  const [assignedToUserId, setAssignedToUserId] = useState("");

  // Only admin/m_admin can even fetch the user directory (require_admin on
  // /users) -- and analysts are already scoped to only their own assigned
  // Work Items everywhere in search, so this filter would be redundant
  // for them anyway.
  const canFilterByAnalyst = user?.role === "admin" || user?.role === "m_admin";
  const { data: analysts } = useQuery({
    queryKey: ["search-analyst-options"],
    queryFn: () => apiGet<{ id: string; full_name: string; role: string }[]>("/users", { role: "analyst", is_active: true }),
    enabled: canFilterByAnalyst,
  });

  const { data, isPending, error, refetch } = useQuery({
    queryKey: ["universal-search-full", query, type, platform, status, priority, assignedToUserId],
    queryFn: () => apiGet<UniversalSearchResponse>("/search", {
      q: query,
      type: type || undefined, platform: platform || undefined, status: status || undefined, priority: priority || undefined,
      assigned_to_user_id: assignedToUserId || undefined,
    }),
    enabled: query.length >= 2,
  });

  return (
    <div className="page">
      <PageHeader icon={<Search size={22} />} title="Search Results" subtitle={`Results for "${query}"`} />

      <div className="filter-bar">
        <label className="filter-label">
          Type:{" "}
          <select value={type} onChange={(e) => setType(e.target.value)}>
            {TYPES.map((t) => <option key={t.value} value={t.value}>{t.label}</option>)}
          </select>
        </label>
        <label className="filter-label">
          Platform:{" "}
          <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
            {PLATFORMS.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </label>
        <label className="filter-label">
          Status:{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </select>
        </label>
        <label className="filter-label">
          Priority:{" "}
          <select value={priority} onChange={(e) => setPriority(e.target.value)}>
            {PRIORITIES.map((p) => <option key={p.value} value={p.value}>{p.label}</option>)}
          </select>
        </label>
        {canFilterByAnalyst && (
          <label className="filter-label">
            Assigned To:{" "}
            <select value={assignedToUserId} onChange={(e) => setAssignedToUserId(e.target.value)}>
              <option value="">All</option>
              {(analysts ?? []).map((a) => <option key={a.id} value={a.id}>{a.full_name}</option>)}
            </select>
          </label>
        )}
      </div>

      {error && <ErrorState title="Search failed" body="We couldn't complete this search right now." onRetry={() => refetch()} />}
      {isPending && <LoadingState label="Searching…" />}
      {data && data.total === 0 && (
        <EmptyState
          icon={<Search size={19} />}
          title="No results found"
          body={
            <>
              No results found for "{query}".<br />
              Try searching by: complaint number, URL, Telegram channel, analyst, status, or priority.
            </>
          }
        />
      )}

      {data && data.complaints.length > 0 && (
        <>
          <h2 className="section-heading">Complaints ({data.complaints.length})</h2>
          <div className="table-scroll">
          <table className="data-table" style={{ marginBottom: 20 }}>
            <thead><tr><th>Complaint #</th><th>Priority</th><th>Status</th></tr></thead>
            <tbody>
              {data.complaints.map((c) => (
                <tr key={c.id} className="clickable-row" onClick={() => navigate(`/complaints/${c.id}`)}>
                  <td className="mono">{c.complaint_number}</td>
                  <td><PriorityBadge priority={c.priority} /></td>
                  <td><StatusBadge status={c.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}

      {data && data.work_items.length > 0 && (
        <>
          <h2 className="section-heading">Work Items ({data.work_items.length})</h2>
          <div className="table-scroll">
          <table className="data-table" style={{ marginBottom: 20 }}>
            <thead><tr><th>Target</th><th>Complaint #</th><th>Platform</th><th>Status</th></tr></thead>
            <tbody>
              {data.work_items.map((w) => (
                <tr key={w.id} className="clickable-row" onClick={() => navigate(`/complaints/${w.complaint_id}`)}>
                  <td className="table-cell-truncate"><TargetLink url={w.target_url} platform={w.platform} fallbackLabel={w.target_name} /></td>
                  <td>{w.complaint_number}</td>
                  <td><span className="platform-tag">{w.platform}</span></td>
                  <td>{w.investigation_classification === "duplicate" ? <StatusBadge status="duplicate" /> : <StatusBadge status={w.status} />}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}

      {data && data.reports.length > 0 && (
        <>
          <h2 className="section-heading">Reports ({data.reports.length})</h2>
          <div className="table-scroll">
          <table className="data-table" style={{ marginBottom: 20 }}>
            <thead><tr><th>Report</th><th>Complaint #</th><th>Snippet</th></tr></thead>
            <tbody>
              {data.reports.map((r) => (
                <tr key={r.id} className="clickable-row" onClick={() => navigate("/report-intelligence")}>
                  <td className="mono">{r.report_name}</td>
                  <td>{r.complaint_number ?? "Not Linked"}</td>
                  <td className="text-muted">{r.matched_snippet}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}

      {data && data.users.length > 0 && (
        <>
          <h2 className="section-heading">Analysts / Users ({data.users.length})</h2>
          <div className="table-scroll">
          <table className="data-table">
            <thead><tr><th>Name</th><th>Username</th><th>Role</th></tr></thead>
            <tbody>
              {data.users.map((u) => (
                <tr key={u.id} className="clickable-row" onClick={() => navigate("/users")}>
                  <td>{u.full_name}</td>
                  <td className="mono">{u.username}</td>
                  <td style={{ textTransform: "capitalize" }}>{u.role === "m_admin" ? "M-Admin" : u.role}</td>
                </tr>
              ))}
            </tbody>
          </table>
          </div>
        </>
      )}
    </div>
  );
}
