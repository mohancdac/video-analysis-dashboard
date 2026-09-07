export interface DailyReportLinkedWorkItem {
  target_id: string;
  target_name: string;
  complaint_number: string;
}

/** Where a Daily Reports row's report actually came from. An
 * analyst_submission is a Google Doc a person pasted (it has a
 * report_link_id and goes through download/ingest); every other value is
 * a file an external service generated automatically (it has an
 * external_job_id and is downloaded directly, with nothing to ingest). */
export type DailyReportSource =
  | "analyst_submission"
  | "telegram_scraper"
  | "web_scraper"
  | "web_investigator";

export interface DailyReportSubmission {
  /** Null for a scraper-generated row -- those are identified by
   * external_job_id instead, and use a different download route. */
  report_link_id: string | null;
  external_job_id?: string | null;
  report_source: DailyReportSource;
  report_file_name?: string | null;
  time: string | null;
  analyst: string | null;
  complaint_id: string;
  complaint_number: string;
  platform: string;
  target_name: string;
  target_url: string | null;
  work_item_id: string;
  google_doc_url: string;
  download_status: string | null;
  report_document_id: string | null;
  local_file_path: string | null;
  needs_ingestion: boolean;
  error_message: string | null;
  /** Every OTHER Work Item linked to the same report_document_id via
   * "Link Existing Report" -- empty until the report is ingested. */
  linked_work_items: DailyReportLinkedWorkItem[];
}
