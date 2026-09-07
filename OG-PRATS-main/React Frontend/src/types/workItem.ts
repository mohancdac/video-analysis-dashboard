export interface AgingInfo {
  level: string;
  since: string;
  duration: string;
  hours: number;
}

export interface WorkItem {
  id: string;
  platform: string;
  target_name: string;
  target_url: string | null;
  created_at: string | null;
  status: "pending" | "completed" | "not_available";
  priority: "low" | "medium" | "high";
  is_not_available: boolean;
  not_available_reason: string | null;
  website_status: "available" | "not_available" | "other" | null;
  availability_status: "reachable" | "needs_manual_verification" | "confirmed_offline" | "not_checked" | null;
  availability_remarks: string | null;
  remarks: string | null;
  investigation_classification: string | null;
  duplicate_of_target_id: string | null;
  assigned_to_user_id: string | null;
  assigned_to_name: string | null;
  assigned_at: string | null;
  pending_since: string | null;
  unassigned_aging: AgingInfo | null;
  pending_aging: AgingInfo | null;
  report_link: {
    id: string;
    google_doc_url: string;
    download_status: string;
    report_document_id: string | null;
    /** Set when this Work Item was selected via "Link Work Items" during
     * a DIFFERENT Work Item's Submit Report flow -- points at that
     * primary submission's own report_link.id. Null for an ordinary,
     * independent submission (including the primary one itself). */
    co_submitted_with_report_link_id: string | null;
  } | null;
  has_report: boolean;
  report_document_id: string | null;
  report_name: string | null;
  duplicate_of_complaint_number: string | null;
  /** GLOBAL, bidirectional list of every OTHER complaint where this exact
   * same target appears -- computed from the shared canonical indicator,
   * not the one-way duplicate_of_target_id chain above. Populated for
   * every occurrence, including the original -- an original with 3
   * repeats has 3 entries here too, not an empty list. */
  related_occurrences: {
    target_id: string;
    complaint_id: string;
    complaint_number: string;
    target_name: string;
    status: string;
  }[];
}

export interface ComplaintDetail {
  complaint: import("./complaint").ComplaintSummary;
  targets: WorkItem[];
}
