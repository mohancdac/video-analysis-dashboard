export interface BulkAddResultRow {
  platform: string;
  target_name: string | null;
  classification: string | null;
  duplicate_of_complaint_number: string | null;
  error: string | null;
}

export interface BulkAddSummary {
  total_submitted: number;
  created: number;
  new_investigation: number;
  duplicates: number;
  previously_not_available: number;
  existing_report_found: number;
  invalid: number;
  /** Already an active Work Item on THIS complaint (any status, added
   * via Bulk Add, Manual Add, or any other path) -- skipped, no row
   * created. Distinct from `duplicates` above, which IS a created row,
   * just flagged as investigating an already-known site under a
   * different complaint. */
  already_existing: number;
  /** The same normalized link appeared more than once in this exact
   * pasted batch -- only the first occurrence was processed. */
  duplicate_in_input: number;
}

export interface BulkAddPreviewResponse {
  preview: boolean;
  summary: BulkAddSummary;
  results: BulkAddResultRow[];
}
