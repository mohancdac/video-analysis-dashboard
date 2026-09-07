export interface PlatformWorkItem {
  id: string;
  complaint_id: string;
  complaint_number: string;
  platform: string;
  target_name: string;
  target_url: string | null;
  duplicate_of_complaint_number: string | null;
  assigned_to_name: string | null;
  status: string;
  priority: string;
  investigation_classification: string | null;
  created_at: string | null;
  report_link_id: string | null;
  google_doc_url: string | null;
  report_document_id: string | null;
  report_name: string | null;
  has_report: boolean;
  availability_status: "reachable" | "needs_manual_verification" | "confirmed_offline" | "not_checked" | null;
  report_via_original: boolean;
}

/** Always computed unfiltered for the whole platform -- independent of
 * whatever search/status filters are currently applied to the table below
 * it, so `total` here always matches the Dashboard's own platform-wise
 * Work Item count (see backend `dashboard_stats.platform_work_item_stats`). */
export interface PlatformWorkItemSummary {
  platform: string;
  total: number;
  completed: number;
  duplicates: number;
  pending: number;
  not_available: number;
}
