export interface ReportIntelligenceResult {
  id: string;
  report_name: string;
  complaint_number: string | null;
  platform: string;
  matched_snippet: string;
  file_path: string;
  file_hash: string;
}

export interface ReportIntelligenceSearchData {
  query: string;
  items: ReportIntelligenceResult[];
}
