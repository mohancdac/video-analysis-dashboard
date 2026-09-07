import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { Search, Eye, CheckCircle2, Copy, Clock, AlertTriangle, Layers } from "lucide-react";
import { apiGetWithMeta, viewReportIntelligenceDocument } from "../api/client";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { StatusBadge, PriorityBadge, platformMeta, AvailabilityBadge } from "../components/ui/Badges";
import { TargetLink } from "../components/ui/ExternalLink";
import { ReportAction } from "../components/ui/ReportAction";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { PlatformWorkItem, PlatformWorkItemSummary } from "../types/platformWorkItem";
import type { PaginationMeta } from "../types/complaint";

const PLATFORM_LABELS: Record<string, string> = { website: "Website", telegram: "Telegram", android: "Android", ios: "iOS" };
const STATUSES = [
  { value: "completed", label: "Completed" },
  { value: "pending", label: "Pending" },
  { value: "duplicate", label: "Duplicate" },
  { value: "not_available", label: "Not Available" },
];

function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

export default function PlatformWorkItemsPage() {
  const [searchParams] = useSearchParams();
  const platform = searchParams.get("platform") ?? "website";
  const navigate = useNavigate();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<string[]>([]);
  const [targetSearchInput, setTargetSearchInput] = useState("");
  const [complaintSearchInput, setComplaintSearchInput] = useState("");
  const pageSize = 25;

  const debouncedTargetSearch = useDebouncedValue(targetSearchInput, 400);
  const debouncedComplaintSearch = useDebouncedValue(complaintSearchInput, 400);

  // Reset to page 1 whenever the platform or any filter changes --
  // otherwise a filter change could leave the user on a now-nonexistent page.
  useEffect(() => {
    setPage(1);
  }, [platform, statusFilter, debouncedTargetSearch, debouncedComplaintSearch]);

  // Clear the filters when switching platforms via the Dashboard -- a
  // leftover search term or status filter from Website shouldn't silently
  // narrow Telegram the moment the user drills into it.
  useEffect(() => {
    setTargetSearchInput("");
    setComplaintSearchInput("");
    setStatusFilter([]);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [platform]);

  const { data, isPending, error, refetch } = useQuery({
    queryKey: ["platform-work-items", platform, statusFilter, debouncedTargetSearch, debouncedComplaintSearch, page],
    queryFn: () => apiGetWithMeta<PlatformWorkItem[]>("/work-items", {
      platform, page, page_size: pageSize,
      // OR-combined at the backend -- selecting multiple statuses means
      // "any of these", never an AND, matching the explicit requirement.
      status: statusFilter.length ? statusFilter : undefined,
      search_target: debouncedTargetSearch.trim() || undefined,
      search_complaint: debouncedComplaintSearch.trim() || undefined,
    }),
  });

  const [openError, setOpenError] = useState<string | null>(null);

  function handleViewReport(googleDocUrl: string) {
    window.open(googleDocUrl, "_blank", "noopener,noreferrer");
  }

  async function handleViewIntelDocument(reportDocumentId: string) {
    setOpenError(null);
    try {
      await viewReportIntelligenceDocument(reportDocumentId);
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : "Failed to open report.");
    }
  }

  function toggleStatus(value: string) {
    setStatusFilter((prev) => (prev.includes(value) ? prev.filter((s) => s !== value) : [...prev, value]));
  }

  function clearFilters() {
    setStatusFilter([]);
    setTargetSearchInput("");
    setComplaintSearchInput("");
  }

  const items = data?.data ?? [];
  const pagination = data?.meta?.pagination as PaginationMeta | undefined;
  const summary = data?.meta?.summary as PlatformWorkItemSummary | undefined;
  const label = PLATFORM_LABELS[platform] ?? platform;
  const meta = platformMeta(platform);
  const filtersActive = statusFilter.length > 0 || targetSearchInput.trim() !== "" || complaintSearchInput.trim() !== "";

  return (
    <div className="page">
      <button className="back-link" onClick={() => navigate(-1)}>
        <span className="back-link-arrow" aria-hidden="true">←</span> Back
      </button>
      <PageHeader
        icon={meta.icon}
        title={`${label} Work Items`}
        subtitle={pagination ? `Showing ${summary?.total ?? pagination.total_items} ${label} Work Item(s) across all complaints — Total always matches the Dashboard's own ${label} count.` : "Loading…"}
      />

      {/* Intentionally independent of the search/status filters below --
          this summary must always equal the Dashboard's platform-wise
          count, not whatever the table happens to be filtered to. */}
      <div className="metric-grid">
        <MetricCard label="Total" value={summary?.total ?? "—"} icon={<Layers size={13} />} />
        <MetricCard label="Completed" value={summary?.completed ?? "—"} accent="success" icon={<CheckCircle2 size={13} />} />
        <MetricCard label="Duplicates" value={summary?.duplicates ?? "—"} icon={<Copy size={13} />} />
        <MetricCard label="Pending" value={summary?.pending ?? "—"} accent="warning" icon={<Clock size={13} />} />
        <MetricCard label="Not Available" value={summary?.not_available ?? "—"} accent="danger" icon={<AlertTriangle size={13} />} />
      </div>

      <div className="filter-bar">
        <div className="search-input-wrap">
          <Search size={13} />
          <input
            className="search-input has-icon"
            type="text"
            placeholder="Search Work Item / Target…"
            value={targetSearchInput}
            onChange={(e) => setTargetSearchInput(e.target.value)}
          />
        </div>
        <div className="search-input-wrap">
          <Search size={13} />
          <input
            className="search-input has-icon"
            type="text"
            placeholder="Search Complaint Number…"
            value={complaintSearchInput}
            onChange={(e) => setComplaintSearchInput(e.target.value)}
          />
        </div>

        <div className="filter-group">
          <span className="filter-label">Status</span>
          {STATUSES.map((s) => (
            <label key={s.value} className="filter-chip">
              <input type="checkbox" checked={statusFilter.includes(s.value)} onChange={() => toggleStatus(s.value)} />
              {s.label}
            </label>
          ))}
        </div>
        {filtersActive && (
          <button className="link-button" onClick={clearFilters}>Clear filters</button>
        )}
      </div>

      {error && <ErrorState title="Unable to load Work Items" body="We couldn't retrieve the Work Items right now." onRetry={() => refetch()} />}
      {openError && <div className="alert alert-error"><span className="alert-body">{openError}</span></div>}
      {isPending && <LoadingState label="Loading Work Items…" />}
      {!isPending && !error && items.length === 0 && (
        <EmptyState title="No Work Items found" body={`No ${label} Work Items match the current filters.`} />
      )}

      {items.length > 0 && (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Complaint #</th>
              <th>Work Item / Target</th>
              <th>Duplicate Of</th>
              <th>Assigned</th>
              <th>Status</th>
              {platform === "website" && <th>Availability</th>}
              <th>Priority</th>
              <th>Report</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => {
              const isDuplicate = item.investigation_classification === "duplicate";
              return (
                <tr key={item.id}>
                  <td className="mono">{item.complaint_number}</td>
                  <td><TargetLink url={item.target_url} platform={item.platform} fallbackLabel={item.target_name} /></td>
                  <td>
                    {isDuplicate ? (
                      item.duplicate_of_complaint_number ? (
                        <button
                          className="link-button"
                          onClick={() => navigate(`/complaints?q=${encodeURIComponent(item.duplicate_of_complaint_number!)}`)}
                        >
                          Complaint {item.duplicate_of_complaint_number}
                        </button>
                      ) : (
                        <span className="text-muted">Unknown</span>
                      )
                    ) : (
                      <span className="text-faint">—</span>
                    )}
                  </td>
                  <td>{item.assigned_to_name ?? <span className="text-muted">Unassigned</span>}</td>
                  <td><StatusBadge status={item.status} /></td>
                  {platform === "website" && <td><AvailabilityBadge status={item.availability_status} /></td>}
                  <td><PriorityBadge priority={item.priority} /></td>
                  <td>
                    <ReportAction
                      googleDocUrl={item.google_doc_url}
                      reportDocumentId={item.report_document_id}
                      viaOriginal={item.report_via_original}
                      onView={handleViewReport}
                      onViewIntelDocument={handleViewIntelDocument}
                    />
                  </td>
                  <td>
                    <button
                      className="chip-btn"
                      title="Open this Work Item's complaint"
                      onClick={() => navigate(`/complaints/${item.complaint_id}`)}
                    >
                      <Eye size={11} /> View
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
      )}

      {pagination && pagination.total_pages > 1 && (
        <div className="pagination-bar">
          <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>← Previous</button>
          <span>Page {pagination.page} of {pagination.total_pages} ({pagination.total_items} total)</span>
          <button disabled={page >= pagination.total_pages} onClick={() => setPage((p) => p + 1)}>Next →</button>
        </div>
      )}
    </div>
  );
}
