import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ScanSearch, Search, ExternalLink, AlertTriangle } from "lucide-react";
import { apiGet, viewReportIntelligenceDocument } from "../api/client";
import { PageHeader } from "../components/ui/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { ReportIntelligenceSearchData } from "../types/reportIntelligence";

/** Safely renders a snippet containing <mark>...</mark> markers as actual
 * highlighted spans -- never dangerouslySetInnerHTML. Splits on the exact
 * tag boundaries the backend produces (both the full-text-search path's
 * ts_headline() and the identifier-match path's match-centered window use
 * the same <mark> convention) and renders each piece as plain React
 * text/elements, so no HTML is ever injected/parsed from the string itself. */
function HighlightedSnippet({ text }: { text: string }) {
  const parts = text.split(/(<mark>.*?<\/mark>)/g);
  return (
    <>
      {parts.map((part, i) => {
        const match = part.match(/^<mark>(.*?)<\/mark>$/);
        return match ? <mark key={i}>{match[1]}</mark> : part;
      })}
    </>
  );
}

export default function ReportIntelligencePage() {
  const [inputValue, setInputValue] = useState("");
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [openingId, setOpeningId] = useState<string | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const navigate = useNavigate();

  const { data, isPending, isFetching, error, refetch } = useQuery({
    queryKey: ["report-intelligence-search", submittedQuery],
    queryFn: () => apiGet<ReportIntelligenceSearchData>("/prototype/report-intelligence/search", { query: submittedQuery }),
    enabled: submittedQuery.length >= 2,
  });

  function runSearch() {
    if (inputValue.trim().length >= 2) setSubmittedQuery(inputValue.trim());
  }

  async function handleOpen(reportId: string) {
    setOpeningId(reportId);
    setOpenError(null);
    try {
      await viewReportIntelligenceDocument(reportId);
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : "Failed to open report.");
    } finally {
      setOpeningId(null);
    }
  }

  const results = data?.items ?? [];

  return (
    <div className="page">
      <PageHeader icon={<ScanSearch size={22} />} title="Report Repository" subtitle="Search indexed report content by keyword, URL, or channel name." />

      <div className="filter-bar">
        <div className="search-input-wrap">
          <Search size={13} />
          <input
            className="search-input has-icon"
            type="text"
            placeholder="Search report content, indicator URLs…"
            value={inputValue}
            onChange={(e) => setInputValue(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && runSearch()}
            style={{ minWidth: 380 }}
          />
        </div>
        <button className="btn-primary" onClick={runSearch} disabled={inputValue.trim().length < 2}>
          <Search size={13} /> Search
        </button>
      </div>

      {error && <ErrorState title="Search failed" body="We couldn't complete this search right now." onRetry={() => refetch()} />}
      {openError && <div className="alert alert-error"><AlertTriangle size={14} /><span className="alert-body">{openError}</span></div>}
      {(isPending || isFetching) && submittedQuery && <LoadingState label="Searching…" />}

      {submittedQuery && !isFetching && !error && (
        <>
          <p className="text-muted" style={{ fontSize: 12.5, marginBottom: 12 }}>{results.length} result(s) for "{submittedQuery}"</p>
          {results.length === 0 ? (
            <EmptyState
              icon={<ScanSearch size={19} />}
              title="No matches found"
              body="If you expected a hit on a URL that's definitely in a report, this may be a known indexing edge case — try a shorter fragment of the URL rather than the full link."
            />
          ) : (
            <div className="table-scroll">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Complaint</th><th>Platform</th><th>Report</th><th>Matched Content</th><th>Action</th>
                </tr>
              </thead>
              <tbody>
                {results.map((r) => (
                  <tr key={r.id}>
                    <td>
                      {r.complaint_number ? (
                        <button
                          className="link-button"
                          onClick={() => navigate(`/complaints?q=${encodeURIComponent(r.complaint_number!)}`)}
                        >
                          {r.complaint_number}
                        </button>
                      ) : (
                        <span className="text-faint">Not Linked</span>
                      )}
                    </td>
                    <td><span className="platform-tag" style={{ textTransform: "capitalize" }}>{r.platform}</span></td>
                    <td className="mono table-cell-truncate" title={r.report_name}>{r.report_name}</td>
                    <td className="text-muted" style={{ maxWidth: 380, fontSize: 12.5 }}><HighlightedSnippet text={r.matched_snippet} /></td>
                    <td>
                      <button className="report-btn" disabled={openingId === r.id} onClick={() => handleOpen(r.id)}>
                        <ExternalLink size={11} /> {openingId === r.id ? "Opening…" : "View Report"}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            </div>
          )}
        </>
      )}
    </div>
  );
}
