export interface SearchComplaintResult {
  id: string;
  complaint_number: string;
  priority: string;
  status: string;
}

export interface SearchWorkItemResult {
  id: string;
  complaint_id: string;
  complaint_number: string;
  platform: string;
  target_name: string;
  target_url: string | null;
  status: string;
  priority: string;
  investigation_classification: string | null;
}

export interface SearchUserResult {
  id: string;
  username: string;
  full_name: string;
  role: string;
}

export interface SearchReportResult {
  id: string;
  report_name: string;
  platform: string;
  complaint_number: string | null;
  matched_snippet: string;
}

export interface UniversalSearchResponse {
  query: string;
  total: number;
  complaints: SearchComplaintResult[];
  work_items: SearchWorkItemResult[];
  users: SearchUserResult[];
  reports: SearchReportResult[];
}
