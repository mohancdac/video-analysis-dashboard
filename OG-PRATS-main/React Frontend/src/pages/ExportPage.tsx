import { useState } from "react";
import * as XLSX from "xlsx";
import { Download, AlertTriangle, Info, Eye } from "lucide-react";
import { apiGet, apiGetWithMeta } from "../api/client";
import { PageHeader } from "../components/ui/MetricCard";
import type { ComplaintSummary, PaginationMeta } from "../types/complaint";
import type { PlatformWorkItem, PlatformWorkItemSummary } from "../types/platformWorkItem";

type ExportType = "register" | "pending" | "completed" | "not_available" | "duplicates" | "by_status" | "by_platform" | "work_items";

const PLATFORMS = ["website", "telegram", "android", "ios"] as const;

interface DuplicateRow {
  complaint_number: string;
  role: "original" | "duplicate";
  duplicate_of_complaint_number: string | null;
  duplicate_count: number;
  status: string;
  priority: string;
}

const PLATFORM_LABELS: Record<string, string> = { website: "Website", telegram: "Telegram", android: "Android", ios: "iOS" };

const EXPORT_TYPE_OPTIONS: { value: ExportType; label: string }[] = [
  { value: "register", label: "Complaint Register (all)" },
  { value: "pending", label: "Pending (not yet completed)" },
  { value: "completed", label: "Completed" },
  { value: "not_available", label: "Not Available" },
  { value: "duplicates", label: "Duplicates (original, duplicate of, count)" },
  { value: "by_status", label: "By Status (one sheet per status)" },
  { value: "by_platform", label: "By Platform (one sheet per platform)" },
  { value: "work_items", label: "Work Items (individual status + counts, all platforms)" },
];

function buildComplaintRows(items: ComplaintSummary[]) {
  return items.map((c) => ({
    "Complaint Number": c.complaint_number,
    "Subject": c.subject,
    "Received Date": c.received_date,
    "Priority": c.priority,
    "Status": (c.status ?? "").replace(/_/g, " "),
    "Platforms": c.platforms.map((p) => PLATFORM_LABELS[p] ?? p).join(", "),
    "Targets": c.target_count,
    "Reports Submitted": c.reports_submitted,
    "Remarks": c.remarks,
  }));
}

function buildDuplicateRows(items: DuplicateRow[]) {
  return items.map((d) => ({
    "Complaint Number": d.complaint_number,
    "Role": d.role === "original" ? "Original" : "Duplicate",
    "Duplicate Of": d.duplicate_of_complaint_number ?? "—",
    "Duplicate Count": d.role === "original" ? d.duplicate_count : "—",
    "Status": (d.status ?? "").replace(/_/g, " "),
    "Priority": d.priority,
  }));
}

function buildWorkItemRows(items: PlatformWorkItem[]) {
  return items.map((w) => ({
    "Complaint Number": w.complaint_number,
    "Platform": PLATFORM_LABELS[w.platform] ?? w.platform,
    "Target Name": w.target_name,
    "Target URL": w.target_url ?? "—",
    "Status": (w.status ?? "").replace(/_/g, " "),
    "Priority": w.priority,
    "Availability": w.availability_status ? w.availability_status.replace(/_/g, " ") : "—",
    "Duplicate Of": w.duplicate_of_complaint_number ?? "—",
    "Assigned To": w.assigned_to_name ?? "Unassigned",
    "Has Report": w.has_report ? "Yes" : "No",
    "Created": w.created_at ? w.created_at.slice(0, 10) : "—",
  }));
}

/** One row per platform plus a grand-total row, built from each
 * platform's own `meta.summary` -- the SAME authoritative counts the
 * Platform Work Items page shows, computed server-side and independent
 * of pagination, so this always matches the Dashboard's own counts
 * rather than recomputing (and risking drift) from the row list. */
function buildWorkItemCountRows(countsByPlatform: Partial<Record<string, PlatformWorkItemSummary>>) {
  const rows = PLATFORMS
    .filter((p) => countsByPlatform[p])
    .map((p) => {
      const s = countsByPlatform[p]!;
      return {
        "Platform": PLATFORM_LABELS[p] ?? p,
        "Total": s.total,
        "Completed": s.completed,
        "Pending": s.pending,
        "Duplicates": s.duplicates,
        "Not Available": s.not_available,
      };
    });

  const grandTotal = rows.reduce(
    (acc, r) => ({
      "Platform": "All Platforms (Total)",
      "Total": acc.Total + r.Total,
      "Completed": acc.Completed + r.Completed,
      "Pending": acc.Pending + r.Pending,
      "Duplicates": acc.Duplicates + r.Duplicates,
      "Not Available": acc["Not Available"] + r["Not Available"],
    }),
    { "Platform": "All Platforms (Total)", "Total": 0, "Completed": 0, "Pending": 0, "Duplicates": 0, "Not Available": 0 },
  );

  return [...rows, grandTotal];
}

/** GET /work-items only ever returns one page (max page_size 200) for one
 * platform at a time -- unlike /complaints, it has no `all=true` bypass.
 * This loops every page for one platform so the export gets every Work
 * Item, not just the first 200. */
async function fetchAllWorkItemsForPlatform(
  platform: string,
): Promise<{ items: PlatformWorkItem[]; summary?: PlatformWorkItemSummary }> {
  const pageSize = 200;
  const first = await apiGetWithMeta<PlatformWorkItem[]>("/work-items", { platform, page: 1, page_size: pageSize });
  const pagination = first.meta?.pagination as PaginationMeta | undefined;
  const summary = first.meta?.summary as PlatformWorkItemSummary | undefined;
  const items = [...first.data];

  const totalPages = pagination?.total_pages ?? 1;
  for (let page = 2; page <= totalPages; page++) {
    const next = await apiGetWithMeta<PlatformWorkItem[]>("/work-items", { platform, page, page_size: pageSize });
    items.push(...next.data);
  }

  return { items, summary };
}

/** Excel sheet names: max 31 characters, no : \ / ? * [ ] characters. */
function safeSheetName(name: string): string {
  return name.replace(/[:\\/?*[\]]/g, "").slice(0, 31) || "Sheet";
}

// A single-sheet export's preview and a multi-sheet export's preview are
// the same shape here -- just with one entry vs several -- so the same
// preview UI and the same download step handle both without a branch.
type PreviewSheets = Record<string, Record<string, unknown>[]>;

export default function ExportPage() {
  const [exportType, setExportType] = useState<ExportType>("register");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<PreviewSheets | null>(null);

  async function handlePreview() {
    setLoading(true);
    setError(null);
    setPreview(null);
    try {
      let sheets: PreviewSheets;

      if (exportType === "duplicates") {
        const items = await apiGet<DuplicateRow[]>("/complaints/duplicates-export");
        sheets = { "Duplicates": buildDuplicateRows(items) };
      } else if (exportType === "work_items") {
        const countsByPlatform: Partial<Record<string, PlatformWorkItemSummary>> = {};
        const allItems: PlatformWorkItem[] = [];
        for (const platform of PLATFORMS) {
          const { items, summary } = await fetchAllWorkItemsForPlatform(platform);
          allItems.push(...items);
          if (summary) countsByPlatform[platform] = summary;
        }
        sheets = {
          "Counts": buildWorkItemCountRows(countsByPlatform),
          "Work Items": buildWorkItemRows(allItems),
        };
      } else if (exportType === "by_status") {
        const items = await apiGet<ComplaintSummary[]>("/complaints", { all: true });
        const grouped: Record<string, ComplaintSummary[]> = {};
        for (const c of items) {
          const key = (c.status ?? "unknown").replace(/_/g, " ").replace(/\b\w/g, (ch) => ch.toUpperCase());
          (grouped[key] ??= []).push(c);
        }
        sheets = Object.fromEntries(
          Object.entries(grouped).map(([status, group]) => [safeSheetName(status), buildComplaintRows(group)]),
        );
      } else if (exportType === "by_platform") {
        const items = await apiGet<ComplaintSummary[]>("/complaints", { all: true });
        const grouped: Record<string, ComplaintSummary[]> = {};
        for (const c of items) {
          for (const platform of c.platforms.length ? c.platforms : ["unspecified"]) {
            const key = PLATFORM_LABELS[platform] ?? platform;
            (grouped[key] ??= []).push(c);
          }
        }
        sheets = Object.fromEntries(
          Object.entries(grouped).map(([platform, group]) => [safeSheetName(platform), buildComplaintRows(group)]),
        );
      } else {
        const statusFilter = exportType === "pending" ? ["pending"]
          : exportType === "completed" ? ["completed"]
          : exportType === "not_available" ? ["not_available"]
          : undefined;
        const items = await apiGet<ComplaintSummary[]>("/complaints", { all: true, status: statusFilter });
        sheets = { "Complaints": buildComplaintRows(items) };
      }

      setPreview(sheets);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load preview.");
    } finally {
      setLoading(false);
    }
  }

  function handleDownload() {
    if (!preview) return;
    const workbook = XLSX.utils.book_new();
    for (const [sheetName, rows] of Object.entries(preview)) {
      // An empty sheet would otherwise be silently dropped by some Excel
      // readers -- a single explanatory row keeps every requested sheet
      // genuinely present in the file, matching what the preview showed.
      const sheetRows = rows.length ? rows : [{ "No data": "No rows matched this sheet." }];
      XLSX.utils.book_append_sheet(workbook, XLSX.utils.json_to_sheet(sheetRows), sheetName);
    }
    XLSX.writeFile(workbook, `${exportType}-${new Date().toISOString().slice(0, 10)}.xlsx`);
  }

  const totalRows = preview ? Object.values(preview).reduce((sum, rows) => sum + rows.length, 0) : 0;

  return (
    <div className="page">
      <PageHeader icon={<Download size={22} />} title="Export" subtitle="Preview an Excel export before downloading it." />

      <div className="filter-bar">
        <select
          value={exportType}
          onChange={(e) => { setExportType(e.target.value as ExportType); setPreview(null); }}
          className="search-input"
          style={{ minWidth: 280 }}
        >
          {EXPORT_TYPE_OPTIONS.map((opt) => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
        </select>
        <button className="btn-secondary" onClick={handlePreview} disabled={loading}>
          <Eye size={13} />
          {loading ? "Loading preview…" : "Preview"}
        </button>
        {preview && (
          <button className="btn-primary" onClick={handleDownload}>
            <Download size={13} /> Download Excel
          </button>
        )}
      </div>

      {error && (
        <div className="alert alert-error"><AlertTriangle size={14} /><span className="alert-body">{error}</span></div>
      )}
      {preview && totalRows === 0 && (
        <div className="alert alert-info"><Info size={14} /><span className="alert-body">No rows match this export selection.</span></div>
      )}

      {preview && totalRows > 0 && (
        <>
          <p className="text-muted" style={{ fontSize: 12.5, marginBottom: 14 }}>
            {Object.keys(preview).length > 1
              ? `${Object.keys(preview).length} sheets, ${totalRows} total rows. Showing up to 10 rows per sheet below.`
              : `${totalRows} row(s). Showing up to 10 below.`}
          </p>
          {Object.entries(preview).map(([sheetName, rows]) => (
            <div key={sheetName} style={{ marginBottom: 22 }}>
              <h2 className="section-heading">{sheetName} ({rows.length})</h2>
              {rows.length === 0 ? (
                <p className="text-muted" style={{ fontSize: 13 }}>No rows in this sheet.</p>
              ) : (
                <div className="table-scroll">
                  <table className="data-table">
                    <thead>
                      <tr>{Object.keys(rows[0]).map((col) => <th key={col}>{col}</th>)}</tr>
                    </thead>
                    <tbody>
                      {rows.slice(0, 10).map((row, i) => (
                        <tr key={i}>
                          {Object.keys(rows[0]).map((col) => <td key={col}>{String(row[col] ?? "")}</td>)}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              {rows.length > 10 && <p className="text-faint" style={{ fontSize: 11.5, marginTop: 4 }}>+ {rows.length - 10} more row(s) in the downloaded file.</p>}
            </div>
          ))}
        </>
      )}
    </div>
  );
}
