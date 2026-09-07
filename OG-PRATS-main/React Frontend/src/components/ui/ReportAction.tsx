import { FileText, FileX } from "lucide-react";

/** A Work Item's report action -- the same three states everywhere a
 * report can appear (Complaint Details, Platform Work Items, Daily
 * Reports): a report exists and can be viewed, a report exists via the
 * ORIGINAL of a duplicate (never presented as if it were the duplicate's
 * own unique report), or no report exists at all.
 *
 * A Work Item's report can come from either of two independent
 * relationships -- an analyst's own submitted report (googleDocUrl) or an
 * Admin's "Link Existing Report" attachment (reportDocumentId, opened via
 * Report Intelligence's own secure file-viewing flow). Either one alone
 * means a report is available; a Work Item is only "No Report" when
 * NEITHER exists. googleDocUrl is checked first only because it's the
 * simpler, direct-URL case -- a Work Item is never expected to have both. */
export function ReportAction({
  googleDocUrl,
  reportDocumentId,
  viaOriginal,
  onView,
  onViewIntelDocument,
}: {
  googleDocUrl: string | null;
  reportDocumentId?: string | null;
  viaOriginal?: boolean;
  onView: (url: string) => void;
  onViewIntelDocument?: (reportDocumentId: string) => void;
}) {
  if (googleDocUrl) {
    return (
      <div className="report-cell">
        <button className="report-btn" onClick={() => onView(googleDocUrl)}>
          <FileText size={12} /> View Report
        </button>
        {viaOriginal && <span className="report-via-original">Via original Work Item's report</span>}
      </div>
    );
  }
  if (reportDocumentId && onViewIntelDocument) {
    return (
      <div className="report-cell">
        <button className="report-btn" onClick={() => onViewIntelDocument(reportDocumentId)}>
          <FileText size={12} /> View Report
        </button>
        {viaOriginal && <span className="report-via-original">Via original Work Item's report</span>}
      </div>
    );
  }
  return (
    <span className="report-btn-muted">
      <FileX size={12} />
      No Report
    </span>
  );
}
