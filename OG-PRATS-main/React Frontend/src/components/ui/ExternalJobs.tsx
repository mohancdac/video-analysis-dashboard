import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Loader2, AlertOctagon, Circle, Download, RefreshCw, Send } from "lucide-react";
import { apiGet, apiGetBlob, apiPost } from "../../api/client";

/** Mirrors the backend's ExternalProcessingJob statuses EXACTLY -- these
 * are the only five values the backend can ever return. Notably there is
 * no distinct "processing" state: the external services report back only
 * when a target finishes, so "accepted" (we handed it over, no result
 * yet) is what the UI presents as Processing. That mapping is made once,
 * here, rather than inventing a backend field that doesn't exist. */
export type ExternalJobStatus =
  | "pending"
  | "accepted"
  | "completed"
  | "failed"
  | "dispatch_failed";

export type ExternalService = "telegram_scraper" | "web_scraper" | "web_investigator";

export interface ExternalJob {
  id: string;
  service: ExternalService;
  job_id: string;
  complaint_id: string;
  target_id: string;
  url: string;
  status: ExternalJobStatus;
  error_message: string | null;
  has_report: boolean;
  report_file_name: string | null;
  dispatched_at: string | null;
  completed_at: string | null;
}

export const SERVICE_LABELS: Record<ExternalService, string> = {
  telegram_scraper: "Telegram Scraper",
  web_scraper: "Web Scraper",
  web_investigator: "Web Investigator",
};

const STATUS_LABELS: Record<ExternalJobStatus, string> = {
  pending: "Queued",
  accepted: "Processing",
  completed: "Completed",
  failed: "Failed",
  // Distinct from `failed` on purpose: the service was never reached at
  // all, so no callback is ever coming -- worth telling apart from a
  // target the service accepted and then couldn't process.
  dispatch_failed: "Not Sent",
};

/** A job is terminal when no further callback can change it -- this is
 * what stops polling (spec section 11). */
export function isTerminal(status: ExternalJobStatus): boolean {
  return status === "completed" || status === "failed" || status === "dispatch_failed";
}

export function ExternalStatusBadge({ status }: { status: ExternalJobStatus }) {
  const meta: Record<ExternalJobStatus, { icon: React.ReactNode; tone: string }> = {
    pending: { icon: <Circle size={11} />, tone: "neutral" },
    accepted: { icon: <Loader2 size={11} />, tone: "info" },
    completed: { icon: <CheckCircle2 size={11} />, tone: "success" },
    failed: { icon: <AlertOctagon size={11} />, tone: "danger" },
    dispatch_failed: { icon: <AlertOctagon size={11} />, tone: "danger" },
  };
  const { icon, tone } = meta[status];
  return (
    <span className={`badge badge-scraper-${tone}`}>
      {icon} {STATUS_LABELS[status]}
    </span>
  );
}

export async function downloadExternalReport(job: ExternalJob): Promise<void> {
  const blob = await apiGetBlob(`/external-jobs/${job.id}/download`);
  const url = URL.createObjectURL(blob);
  // A DOCX can't be rendered in a browser tab, so "View" and "Download"
  // are the same real action here -- the file is handed to the OS. The
  // backend exposes only a download route; there is no separate preview
  // endpoint to call, so no separate View button is offered.
  const link = document.createElement("a");
  link.href = url;
  link.download = job.report_file_name || "report.docx";
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

/** ONE query per complaint, shared by every component that needs job
 * state via React Query's cache -- never a polling loop per work item or
 * per service (spec section 11). Polling stops automatically once every
 * job is terminal, and because state lives in the backend (not React
 * state), leaving the page and returning, or a full browser refresh,
 * shows the true current status (section 12). */
export function useExternalJobs(complaintId: string) {
  return useQuery({
    queryKey: ["external-jobs", complaintId],
    queryFn: () => apiGet<ExternalJob[]>(`/complaints/${complaintId}/external-jobs`),
    refetchInterval: (query) => {
      const jobs = query.state.data;
      if (!jobs || jobs.length === 0) return false;
      return jobs.every((j) => isTerminal(j.status)) ? false : 5_000;
    },
    refetchIntervalInBackground: false,
  });
}

export interface ServiceTally {
  total: number;
  queued: number;
  processing: number;
  completed: number;
  failed: number;
}

export function tallyByService(jobs: ExternalJob[], service: ExternalService): ServiceTally {
  const forService = jobs.filter((j) => j.service === service);
  return {
    total: forService.length,
    queued: forService.filter((j) => j.status === "pending").length,
    processing: forService.filter((j) => j.status === "accepted").length,
    completed: forService.filter((j) => j.status === "completed").length,
    // dispatch_failed counts as failed for summary purposes -- both mean
    // "this target produced no result" -- while the per-row badge still
    // distinguishes the two.
    failed: forService.filter((j) => j.status === "failed" || j.status === "dispatch_failed").length,
  };
}

function ServiceTallyBlock({ service, tally }: { service: ExternalService; tally: ServiceTally }) {
  if (tally.total === 0) return null;
  const pct = Math.round((tally.completed / tally.total) * 100);
  return (
    <div style={{ marginBottom: 10 }}>
      <div style={{ fontWeight: 600, fontSize: 12.5, marginBottom: 3 }}>{SERVICE_LABELS[service]}</div>
      <div className="text-muted" style={{ fontSize: 12 }}>
        {tally.completed} / {tally.total} completed ({pct}%)
        {tally.processing > 0 && <> · {tally.processing} processing</>}
        {tally.queued > 0 && <> · {tally.queued} queued</>}
        {tally.failed > 0 && <span style={{ color: "var(--danger)" }}> · {tally.failed} failed</span>}
      </div>
      <div style={{ height: 5, background: "var(--border)", borderRadius: 3, marginTop: 4, overflow: "hidden" }}>
        <div style={{ width: `${pct}%`, height: "100%", background: "var(--success)" }} />
      </div>
    </div>
  );
}

/** Sends this complaint's Telegram and Website targets to their
 * services. Deliberately a manual, explicit action rather than
 * something that fires automatically on Work Item creation: dispatch
 * costs real work on the external engines, and the protocol never
 * specifies an automatic trigger, so inventing one risks flooding them
 * on every bulk import. */
export function DispatchExternalButton({ complaintId }: { complaintId: string }) {
  const queryClient = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [confirming, setConfirming] = useState(false);

  const mutation = useMutation({
    mutationFn: () => apiPost<{ jobs_created: Record<string, number> }>(
      `/complaints/${complaintId}/dispatch-external`,
    ),
    onSuccess: () => {
      setError(null);
      setConfirming(false);
      // Re-read immediately so the newly created jobs (and the polling
      // they trigger) appear without waiting for the next poll tick.
      queryClient.invalidateQueries({ queryKey: ["external-jobs", complaintId] });
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Dispatch failed."),
  });

  return (
    <div style={{ marginBottom: 12 }}>
      {confirming ? (
        <span style={{ display: "inline-flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          <span style={{ fontSize: 12.5 }}>
            Send every Telegram and Website Work Item on this complaint to the processing services?
          </span>
          <button className="btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? "Sending…" : "Confirm"}
          </button>
          <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setConfirming(false)}>
            Cancel
          </button>
        </span>
      ) : (
        <button className="btn-secondary" onClick={() => setConfirming(true)}>
          <Send size={13} /> Send to Processing Services
        </button>
      )}
      {mutation.isSuccess && !error && (
        <div className="text-muted" style={{ fontSize: 12, marginTop: 6 }}>
          {Object.entries(mutation.data?.jobs_created ?? {}).length === 0
            ? "No eligible Telegram or Website Work Items to send."
            : Object.entries(mutation.data?.jobs_created ?? {})
                .map(([service, count]) => `${SERVICE_LABELS[service as ExternalService] ?? service}: ${count}`)
                .join(" · ")}
        </div>
      )}
      {error && <div className="alert alert-error" style={{ marginTop: 6 }}>{error}</div>}
    </div>
  );
}

/** Per-complaint integration summary (spec section 7) -- built entirely
 * from real backend job rows, never a hardcoded or optimistic value. */
export function ExternalJobsSummary({ complaintId }: { complaintId: string }) {
  const { data: jobs, isError } = useExternalJobs(complaintId);

  if (isError) {
    return (
      <div className="alert alert-error" style={{ marginBottom: 12 }}>
        Could not load integration status. The processing state shown elsewhere may be out of date.
      </div>
    );
  }
  if (!jobs || jobs.length === 0) return null;

  const telegram = tallyByService(jobs, "telegram_scraper");
  const webScraper = tallyByService(jobs, "web_scraper");
  const webInvestigator = tallyByService(jobs, "web_investigator");

  return (
    <>
      <h2 className="section-heading">Integration Status</h2>
      <div className="state-block" style={{ padding: "14px 16px", alignItems: "flex-start", textAlign: "left", marginBottom: 16 }}>
        <ServiceTallyBlock service="telegram_scraper" tally={telegram} />
        <ServiceTallyBlock service="web_scraper" tally={webScraper} />
        <ServiceTallyBlock service="web_investigator" tally={webInvestigator} />
      </div>
    </>
  );
}

/** The per-Work-Item cell. Website targets deliberately render BOTH
 * services as separate lines -- never merged into one combined status,
 * since they finish independently (spec sections 1, 5, 6). */
export function WorkItemIntegrationCell({
  jobs, targetId, onError, canRetry,
}: {
  jobs: ExternalJob[] | undefined; targetId: string;
  onError: (message: string) => void; canRetry: boolean;
}) {
  const queryClient = useQueryClient();
  const mine = (jobs ?? []).filter((j) => j.target_id === targetId);

  const retryMutation = useMutation({
    mutationFn: (jobRowId: string) => apiPost<ExternalJob>(`/external-jobs/${jobRowId}/retry`),
    onSuccess: (updated) => {
      // Re-read so the row flips to Processing and polling resumes.
      queryClient.invalidateQueries({ queryKey: ["external-jobs", updated.complaint_id] });
    },
    onError: (err) => onError(err instanceof Error ? err.message : "Retry failed."),
  });

  if (mine.length === 0) return <span className="text-faint">Not Started</span>;

  async function handleDownload(job: ExternalJob) {
    try {
      await downloadExternalReport(job);
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not download the report.");
    }
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 5 }}>
      {mine.map((job) => (
        <div key={job.id} style={{ display: "flex", flexDirection: "column", gap: 2 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
            <span className="text-faint" style={{ fontSize: 11 }}>{SERVICE_LABELS[job.service]}</span>
            <ExternalStatusBadge status={job.status} />
          </div>
          {/* Only ever offered once the backend confirms a stored report
              exists -- never while processing (spec section 4). */}
          {job.status === "completed" && job.has_report && (
            <button className="report-btn" onClick={() => handleDownload(job)}>
              <Download size={11} /> {job.report_file_name || "Download Report"}
            </button>
          )}
          {/* Shown ONLY for a genuinely failed job, and only to someone
              allowed to dispatch -- the backend refuses a retry on an
              in-flight job, so offering it there would be an action it
              cannot perform (spec section 15). */}
          {canRetry && (job.status === "failed" || job.status === "dispatch_failed") && (
            <button
              className="chip-btn"
              disabled={retryMutation.isPending}
              onClick={() => retryMutation.mutate(job.id)}
            >
              <RefreshCw size={11} /> {retryMutation.isPending ? "Retrying…" : "Retry"}
            </button>
          )}
          {job.error_message && (
            <span style={{ color: "var(--danger)", fontSize: 11 }} title={job.error_message}>
              {job.error_message}
            </span>
          )}
        </div>
      ))}
    </div>
  );
}
