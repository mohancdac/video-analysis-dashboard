export interface ReverificationItem {
  target_id: string;
  complaint_id: string;
  complaint_number: string;
  platform: string;
  target_name: string;
  current_status: string | null;
  previous_status: string | null;
  recheck_enabled: boolean;
  check_interval_minutes: number | null;
  last_checked_at: string | null;
  next_check_at: string | null;
}

export interface ReverificationSummary {
  total_monitored: number;
  due_for_checking: number;
  still_unavailable: number;
  recovered_today: number;
  failed_checks: number;
  /** The actual latest completed verification across every monitored
   * indicator, and the soonest upcoming one -- global values for the
   * Dashboard's own Re-Resolution panel, never the page-load time. */
  last_checked_at: string | null;
  next_check_at: string | null;
}

/** Same shape AppShell's global poller and the Re-Resolution page's own
 * live-progress poller already fetch from GET /reverification/job-status
 * -- used here by the Dashboard's Re-Resolution panel too, all three
 * reading the exact same backend job state. */
export interface ReverificationJobStatus {
  id: string;
  status: string;
  started_at: string | null;
  completed_at: string | null;
  checked_count: number | null;
  recovered_count: number | null;
  error_count: number | null;
  monitored_count: number | null;
  eligible_count: number | null;
  total_targets: number | null;
  processed_targets: number;
  current_target_name: string | null;
  available_count: number;
  not_available_count: number;
  failed_count: number;
}

export interface RecoveredItem {
  target_id: string;
  complaint_id: string;
  complaint_number: string;
  target_name: string;
  previous_status: string | null;
  current_status: string;
  recovered_at: string;
  has_report: boolean;
}

export interface ReverificationResponse {
  items: ReverificationItem[];
  summary: ReverificationSummary;
  recovered_today_details: RecoveredItem[];
}

export interface StartReverificationResult {
  monitored: number;
  eligible: number;
  queued: number;
  recovered: number;
  errors: number;
}
