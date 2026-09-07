export interface ComplaintSummary {
  id: string;
  complaint_number: string;
  subject: string | null;
  received_date: string | null;
  priority: "low" | "medium" | "high";
  status: string;
  remarks: string | null;
  reference_link: string | null;
  duplicate_of_complaint_id: string | null;
  duplicate_of_complaint_number: string | null;
  platforms: string[];
  target_count: number;
  reports_submitted: number;
  completed_count: number;
  pending_count: number;
  not_available_count: number;
}

export type ComplaintListResponse = ComplaintSummary[];

export interface PaginationMeta {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

/** Total/status/platform breakdown of the CURRENTLY FILTERED complaint
 * set on the Complaints list page -- recomputed by the backend from the
 * exact same filter conditions as the table, so this always matches
 * what's actually shown, never a stale unfiltered figure. */
export interface ComplaintListSummary {
  total: number;
  status_counts: Record<string, number>;
  platform_counts: Record<string, number>;
}

export interface ComplaintListFilters {
  page: number;
  page_size: number;
  q?: string;
  platform?: string[];
  status?: string[];
  sort_by: string;
  sort_order: "asc" | "desc";
  dashboard_category?: string;
  aging_level?: string;
}
