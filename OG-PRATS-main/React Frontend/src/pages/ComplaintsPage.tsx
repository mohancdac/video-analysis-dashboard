import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ClipboardList, Search, X, ArrowUp, ArrowDown, SlidersHorizontal } from "lucide-react";
import { apiGetWithMeta } from "../api/client";
import { PageHeader, MetricCard } from "../components/ui/MetricCard";
import { StatusBadge, PriorityBadge, platformMeta, statusLabel } from "../components/ui/Badges";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { ComplaintListResponse, ComplaintListSummary, ComplaintSummary, PaginationMeta } from "../types/complaint";

const PLATFORMS = ["website", "telegram", "android", "ios"];
const STATUSES = ["pending", "completed", "not_available"];
const SORT_OPTIONS = [
  { value: "complaint_number", label: "Complaint Number" }, // default -- natural numeric sort, see below
  { value: "created_at", label: "Newest" },
  { value: "received_date", label: "Received Date" },
  { value: "priority", label: "Priority" },
];

function useDebouncedValue<T>(value: T, delayMs: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

/** Extracts the leading numeric value from a complaint number, regardless
 * of separator or format -- "189-2026", "189/2026", "189.2026", plain
 * "25", or a decimal like "1.0" all resolve to their numeric lead value
 * for comparison. A plain string sort would incorrectly rank "9" after
 * "10"; this avoids that entirely by comparing as numbers. */
function parseComplaintNumber(raw: string): number {
  const match = raw.match(/-?\d+(\.\d+)?/);
  return match ? parseFloat(match[0]) : -Infinity; // unparseable values sort last regardless of direction
}

function naturalCompare(a: string, b: string): number {
  const diff = parseComplaintNumber(a) - parseComplaintNumber(b);
  if (diff !== 0) return diff;
  return a.localeCompare(b); // stable tiebreaker for equal numeric leads
}

/** Complaint-level age, purely derived from the existing received_date --
 * only shown for complaints that are still active (not Completed/Not
 * Available/Closed), matching how "pending age" is meaningful for Work
 * Items elsewhere in this app. No new backend field or business rule --
 * a display-only computation from data that already exists. */
function complaintAge(receivedDate: string | null, status: string): string {
  if (!receivedDate || ["completed", "not_available", "closed"].includes(status)) return "—";
  const days = Math.floor((Date.now() - new Date(receivedDate).getTime()) / (1000 * 60 * 60 * 24));
  if (days < 0) return "—";
  if (days === 0) return "Today";
  if (days === 1) return "1 day";
  return `${days} days`;
}

// List-state persistence -- keeps the user's chosen filters, sort, and page
// alive across a click-into-detail-and-back navigation, since ComplaintsPage
// fully remounts on return and would otherwise fall back to its defaults
// (no filters, sort to "complaint_number"/desc, page to 1).
const LIST_STATE_STORAGE_KEY = "complaints:list-state";

type StoredListState = {
  searchInput: string;
  platformFilter: string[];
  statusFilter: string[];
  sortBy: string;
  sortOrder: "asc" | "desc";
  page: number;
};

function loadStoredListState(): StoredListState | null {
  try {
    const raw = sessionStorage.getItem(LIST_STATE_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw);
    if (
      parsed &&
      typeof parsed.searchInput === "string" &&
      Array.isArray(parsed.platformFilter) &&
      Array.isArray(parsed.statusFilter) &&
      typeof parsed.sortBy === "string" &&
      (parsed.sortOrder === "asc" || parsed.sortOrder === "desc") &&
      Number.isInteger(parsed.page) &&
      parsed.page >= 1
    ) {
      return parsed;
    }
    return null;
  } catch {
    return null;
  }
}

function saveStoredListState(state: StoredListState) {
  try {
    sessionStorage.setItem(LIST_STATE_STORAGE_KEY, JSON.stringify(state));
  } catch {
    // sessionStorage unavailable (private mode, quota, etc.) -- state just
    // won't persist across navigation; not worth surfacing to the user.
  }
}

export default function ComplaintsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const dashboardCategory = searchParams.get("dashboard_category") ?? undefined;
  const platformFromUrl = searchParams.get("platform") ?? undefined;
  const agingLevel = searchParams.get("aging_level") ?? undefined;
  const qFromUrl = searchParams.get("q") ?? undefined;

  // A URL-driven arrival (e.g. a Dashboard card link with ?platform=... or
  // ?q=...) reflects explicit intent for *this* visit and should win. With
  // no such URL param, fall back to whatever was left over from earlier
  // this session so the click-into-detail-and-back case is preserved.
  const stored = loadStoredListState();

  const [searchInput, setSearchInput] = useState(qFromUrl ?? stored?.searchInput ?? "");
  const debouncedSearch = useDebouncedValue(searchInput, 400);

  const [platformFilter, setPlatformFilter] = useState<string[]>(
    platformFromUrl ? [platformFromUrl] : stored?.platformFilter ?? [],
  );
  const [statusFilter, setStatusFilter] = useState<string[]>(stored?.statusFilter ?? []);
  // Defaults stay natural descending by complaint number / page 1, but if
  // the user already had a sort + page going earlier this session, restore
  // that instead -- this is what survives the click-into-detail-and-back
  // remount.
  const [sortBy, setSortBy] = useState(stored?.sortBy ?? "complaint_number");
  const [sortOrder, setSortOrder] = useState<"asc" | "desc">(stored?.sortOrder ?? "desc");
  const [page, setPage] = useState(stored?.page ?? 1);
  const pageSize = 25;

  const isNaturalSort = sortBy === "complaint_number";

  useEffect(() => {
    saveStoredListState({ searchInput, platformFilter, statusFilter, sortBy, sortOrder, page });
  }, [searchInput, platformFilter, statusFilter, sortBy, sortOrder, page]);

  // Skip resetting `page` to 1 on mount (where we've just restored it from
  // sessionStorage) but still reset it on any real filter/sort change.
  // Anchored with a snapshot taken during render itself, not inside the
  // effect -- an effect-order flag (e.g. "isFirstRun.current = false")
  // breaks under React 18 StrictMode, which deliberately fires every
  // effect twice on mount to catch impurities; a boolean flips on the
  // first phantom run, then the second phantom run wrongly treats itself
  // as a real change and wipes the restored page anyway. Comparing against
  // a snapshot taken at render time is immune to how many times the
  // effect body itself gets invoked.
  const filterDeps = [debouncedSearch, platformFilter, statusFilter, dashboardCategory, agingLevel, sortBy];
  const filterSnapshotRef = useRef<string | null>(null);
  if (filterSnapshotRef.current === null) {
    filterSnapshotRef.current = JSON.stringify(filterDeps);
  }
  useEffect(() => {
    const currentSnapshot = JSON.stringify(filterDeps);
    if (filterSnapshotRef.current === currentSnapshot) return;
    filterSnapshotRef.current = currentSnapshot;
    setPage(1);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, filterDeps);

  // Natural complaint-number sort needs every matching complaint at once --
  // it's a client-computed key the backend can't sort by in SQL (a plain
  // ORDER BY on the text column would rank "9" after "10"), so this
  // fetches everything matching the current filters, sorts numerically,
  // then paginates client-side. Other sort modes stay backend-paginated
  // as before, since those ARE real SQL columns.
  const naturalQuery = useQuery({
    queryKey: ["complaints-all", { debouncedSearch, platformFilter, statusFilter, dashboardCategory, agingLevel }],
    queryFn: () =>
      apiGetWithMeta<ComplaintListResponse>("/complaints", {
        q: debouncedSearch || undefined,
        platform: platformFilter.length ? platformFilter : undefined,
        status: statusFilter.length ? statusFilter : undefined,
        all: true,
        dashboard_category: dashboardCategory,
        aging_level: agingLevel,
      }),
    enabled: isNaturalSort,
  });

  const paginatedQuery = useQuery({
    queryKey: ["complaints", { debouncedSearch, platformFilter, statusFilter, sortBy, sortOrder, page, dashboardCategory, agingLevel }],
    queryFn: () =>
      apiGetWithMeta<ComplaintListResponse>("/complaints", {
        q: debouncedSearch || undefined,
        platform: platformFilter.length ? platformFilter : undefined,
        status: statusFilter.length ? statusFilter : undefined,
        sort_by: sortBy,
        sort_order: sortOrder,
        page,
        page_size: pageSize,
        dashboard_category: dashboardCategory,
        aging_level: agingLevel,
      }),
    enabled: !isNaturalSort,
    placeholderData: (previous) => previous,
  });

  const sortedAll = useMemo(() => {
    if (!isNaturalSort || !naturalQuery.data?.data) return [];
    const sorted = [...naturalQuery.data.data].sort((a, b) => naturalCompare(a.complaint_number, b.complaint_number));
    return sortOrder === "desc" ? sorted.reverse() : sorted;
  }, [isNaturalSort, naturalQuery.data, sortOrder]);

  const complaints: ComplaintSummary[] = isNaturalSort
    ? sortedAll.slice((page - 1) * pageSize, page * pageSize)
    : paginatedQuery.data?.data ?? [];

  const pagination: PaginationMeta | undefined = isNaturalSort
    ? {
        page, page_size: pageSize, total_items: sortedAll.length,
        total_pages: Math.max(1, Math.ceil(sortedAll.length / pageSize)),
      }
    : (paginatedQuery.data?.meta?.pagination as PaginationMeta | undefined);

  // Independent of pagination -- always the total/status/platform
  // breakdown of the CURRENTLY FILTERED set from whichever query is
  // active, computed server-side from the exact same filter conditions.
  const summary = (isNaturalSort ? naturalQuery.data?.meta?.summary : paginatedQuery.data?.meta?.summary) as
    ComplaintListSummary | undefined;

  const isLoading = isNaturalSort ? naturalQuery.isPending : paginatedQuery.isPending;
  const error = isNaturalSort ? naturalQuery.error : paginatedQuery.error;
  const refetchAll = () => (isNaturalSort ? naturalQuery.refetch() : paginatedQuery.refetch());

  function togglePlatform(p: string) {
    setPlatformFilter((prev) => (prev.includes(p) ? prev.filter((x) => x !== p) : [...prev, p]));
  }
  function toggleStatus(s: string) {
    setStatusFilter((prev) => (prev.includes(s) ? prev.filter((x) => x !== s) : [...prev, s]));
  }
  function clearFilters() {
    setSearchInput("");
    setPlatformFilter([]);
    setStatusFilter([]);
    setSortBy("complaint_number");
    setSortOrder("desc");
    setPage(1);
    saveStoredListState({
      searchInput: "",
      platformFilter: [],
      statusFilter: [],
      sortBy: "complaint_number",
      sortOrder: "desc",
      page: 1,
    });
    setSearchParams({});
  }

  const hasActiveUrlFilter = Boolean(dashboardCategory || platformFromUrl || agingLevel);

  return (
    <div className="page">
      <PageHeader icon={<ClipboardList size={22} />} title="Complaints" subtitle="Every complaint on file, with its Work Item breakdown at a glance." />

      {/* Total/status/platform breakdown of the CURRENTLY FILTERED set --
          computed server-side from the exact same filter conditions as
          the table below, so selecting Website+Telegram or "Pending"
          changes these numbers the same way it changes the rows. */}
      {summary && (
        <>
          <div className="metric-grid" style={{ marginBottom: 10 }}>
            <MetricCard label="Total Complaints" value={summary.total} />
            {Object.entries(summary.status_counts).map(([status, count]) => (
              <MetricCard
                key={status}
                label={statusLabel(status)}
                value={count}
                accent={status === "completed" ? "success" : status === "not_available" ? "danger" : status === "partially_completed" ? "warning" : undefined}
              />
            ))}
          </div>
          <div className="metric-grid" style={{ marginBottom: 16 }}>
            <MetricCard label="Website" value={summary.platform_counts.website ?? 0} icon={platformMeta("website").icon} />
            <MetricCard label="Telegram" value={summary.platform_counts.telegram ?? 0} icon={platformMeta("telegram").icon} />
            <MetricCard label="Android" value={summary.platform_counts.android ?? 0} icon={platformMeta("android").icon} />
            <MetricCard label="iOS" value={summary.platform_counts.ios ?? 0} icon={platformMeta("ios").icon} />
          </div>
        </>
      )}

      {hasActiveUrlFilter && (
        <div className="alert alert-info">
          <span className="alert-body">
            Filtered by: {dashboardCategory && <strong>{dashboardCategory.replace(/_/g, " ")}</strong>}
            {platformFromUrl && <strong>{platformMeta(platformFromUrl).label}</strong>}
            {agingLevel && <strong>{agingLevel.replace(/_/g, " ")}</strong>}
          </span>
          <button className="link-button" onClick={() => setSearchParams({})}>
            <X size={13} /> Clear
          </button>
        </div>
      )}

      <div className="filter-bar">
        <div className="search-input-wrap">
          <Search size={13} />
          <input
            className="search-input has-icon"
            type="text"
            placeholder="Search complaint number, indicator…"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
          />
        </div>

        <div className="filter-group">
          <span className="filter-label">Platform</span>
          {PLATFORMS.map((p) => (
            <label key={p} className="filter-chip">
              <input type="checkbox" checked={platformFilter.includes(p)} onChange={() => togglePlatform(p)} />
              {platformMeta(p).label}
            </label>
          ))}
        </div>

        <div className="filter-group">
          <span className="filter-label">Status</span>
          {STATUSES.map((s) => (
            <label key={s} className="filter-chip">
              <input type="checkbox" checked={statusFilter.includes(s)} onChange={() => toggleStatus(s)} />
              {statusLabel(s)}
            </label>
          ))}
        </div>

        <select value={sortBy} onChange={(e) => setSortBy(e.target.value)} className="search-input" style={{ minWidth: 0 }}>
          {SORT_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        <button className="btn-secondary" onClick={() => setSortOrder((o) => (o === "asc" ? "desc" : "asc"))}>
          {sortOrder === "asc" ? <ArrowUp size={13} /> : <ArrowDown size={13} />}
          {sortOrder === "asc" ? "Asc" : "Desc"}
        </button>

        <button className="btn-secondary" onClick={clearFilters}>
          <SlidersHorizontal size={13} /> Clear filters
        </button>
      </div>

      {error && <ErrorState title="Unable to load complaints" body="We couldn't retrieve the complaint list right now." onRetry={refetchAll} />}

      {!error && (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Complaint #</th>
              <th>Priority</th>
              <th>Status</th>
              <th>Received</th>
              <th>Age</th>
              <th>Work Items</th>
              <th>Completed</th>
              <th>Pending</th>
              <th>Not Available</th>
            </tr>
          </thead>
          <tbody>
            {complaints.map((c) => (
              <tr key={c.id} className="clickable-row" onClick={() => navigate(`/complaints/${c.id}`)}>
                <td className="mono" style={{ fontWeight: 700, color: "var(--navy)" }}>{c.complaint_number}</td>
                <td><PriorityBadge priority={c.priority} /></td>
                <td><StatusBadge status={c.status} /></td>
                <td>{c.received_date ?? "—"}</td>
                <td>{complaintAge(c.received_date, c.status)}</td>
                <td>{c.target_count}</td>
                <td>{c.completed_count}</td>
                <td>{c.pending_count}</td>
                <td>{c.not_available_count}</td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}

      {isLoading && <LoadingState label="Loading complaints…" />}
      {!isLoading && !error && complaints.length === 0 && (
        <EmptyState title="No complaints found" body="No complaints match the current filters." action={<button className="btn-secondary" onClick={clearFilters}>Clear filters</button>} />
      )}

      {pagination && pagination.total_pages > 1 && (
        <div className="pagination-bar">
          <button disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>
            ← Previous
          </button>
          <span>
            Page {pagination.page} of {pagination.total_pages} ({pagination.total_items} total)
          </span>
          <button disabled={page >= pagination.total_pages} onClick={() => setPage((p) => p + 1)}>
            Next →
          </button>
        </div>
      )}
    </div>
  );
}
