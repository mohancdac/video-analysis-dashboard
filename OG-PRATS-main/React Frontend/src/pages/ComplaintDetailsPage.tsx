import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router-dom";
import {
  Pencil, Trash2, Eye, Send, Link2, Check, X, Plus, ClipboardList, AlertTriangle,
  Circle, FileSearch, FileText, Users, ChevronDown, ChevronUp, SlidersHorizontal,
} from "lucide-react";
import { apiDelete, apiGet, apiPatch, apiPost, apiPostFormData, apiPut, viewReportIntelligenceDocument } from "../api/client";
import type { BulkAddPreviewResponse, BulkAddSummary } from "../types/bulkImport";
import { useAuth } from "../auth/AuthContext";
import { localDateIso } from "../utils/date";
import { StatusBadge, PriorityBadge, AvailabilityBadge, platformMeta } from "../components/ui/Badges";
import { MetricCard, PageHeader } from "../components/ui/MetricCard";
import { TargetLink, PlainExternalLink } from "../components/ui/ExternalLink";
import { LoadingState, ErrorState, EmptyState } from "../components/ui/States";
import { DispatchExternalButton, ExternalJobsSummary, WorkItemIntegrationCell, useExternalJobs } from "../components/ui/ExternalJobs";
import type { ComplaintDetail, WorkItem } from "../types/workItem";

const PRIORITIES = ["low", "medium", "high"] as const;

function useComplaintDetail(complaintId: string) {
  return useQuery({
    queryKey: ["complaint", complaintId],
    queryFn: () => apiGet<ComplaintDetail>(`/complaints/${complaintId}`, { include_previous_investigation: false }),
  });
}

function ComplaintInfoEditor({ complaint }: { complaint: ComplaintDetail["complaint"] }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [complaintNumber, setComplaintNumber] = useState(complaint.complaint_number);
  const [referenceLink, setReferenceLink] = useState(complaint.reference_link ?? "");
  const [remarks, setRemarks] = useState(complaint.remarks ?? "");
  const [receivedDate, setReceivedDate] = useState(complaint.received_date ?? "");

  const mutation = useMutation({
    mutationFn: () =>
      apiPatch<ComplaintDetail>(`/complaints/${complaint.id}`, {
        complaint_number: complaintNumber.trim(),
        reference_link: referenceLink || null, remarks: remarks || null, received_date: receivedDate || null,
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaint.id], updatedDetail);
      setEditing(false);
    },
  });

  function openEditor() {
    // Re-seed from the CURRENT stored values every time editing opens --
    // not whatever was left over from a previous open/cancel -- so
    // re-opening this editor never silently discards what's already there.
    setComplaintNumber(complaint.complaint_number);
    setReferenceLink(complaint.reference_link ?? "");
    setRemarks(complaint.remarks ?? "");
    setReceivedDate(complaint.received_date ?? "");
    setEditing(true);
  }

  if (!editing) {
    return (
      <>
        <div className="case-header-field">
          <span className="info-label">Complaint Number</span>
          <span className="info-value" style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
            {complaint.complaint_number}
            <button className="chip-btn" onClick={openEditor} title="Edit complaint number">
              <Pencil size={11} />
            </button>
          </span>
        </div>
        <div className="case-header-field">
          <span className="info-label">Reference</span>
          {complaint.reference_link ? (
            <PlainExternalLink url={complaint.reference_link}>
              <Link2 size={11} style={{ marginRight: 4, verticalAlign: -1 }} /> Complaint Reference
            </PlainExternalLink>
          ) : (
            <button className="chip-btn" onClick={openEditor}>
              <Plus size={11} /> Add complaint link
            </button>
          )}
        </div>
        <div className="case-header-field">
          <span className="info-label">Received</span>
          <span className="info-value">{complaint.received_date ?? "—"}</span>
        </div>
        <div className="info-full-width">
          <span className="info-label">Remarks</span>{complaint.remarks ?? "None"}{" "}
          <button className="chip-btn" onClick={openEditor}>
            <Pencil size={11} /> Edit
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="info-full-width">
      <span className="info-label">Complaint Number</span>
      <input
        type="text" value={complaintNumber} onChange={(e) => setComplaintNumber(e.target.value)}
        style={{ width: "100%", marginBottom: 8 }}
      />
      <span className="info-label">Reference</span>
      <input type="text" value={referenceLink} onChange={(e) => setReferenceLink(e.target.value)} style={{ width: "100%", marginBottom: 8 }} />
      <span className="info-label">Received Date</span>
      <input type="date" value={receivedDate} onChange={(e) => setReceivedDate(e.target.value)} style={{ marginBottom: 8, display: "block" }} />
      <span className="info-label">Remarks</span>
      <textarea value={remarks} onChange={(e) => setRemarks(e.target.value)} rows={2} style={{ width: "100%" }} />
      <div style={{ display: "flex", gap: 8, marginTop: 6 }}>
        <button className="btn-primary" disabled={mutation.isPending || !complaintNumber.trim()} onClick={() => mutation.mutate()}>
          {mutation.isPending ? "Saving…" : "Save"}
        </button>
        <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setEditing(false)}>Cancel</button>
      </div>
      {mutation.isError && <div className="alert alert-error" style={{ marginTop: 6 }}>{String(mutation.error)}</div>}
    </div>
  );
}

function PriorityEditor({ complaintId, currentPriority }: { complaintId: string; currentPriority: string }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState(currentPriority);

  const mutation = useMutation({
    mutationFn: (priority: string) => apiPatch<ComplaintDetail>(`/complaints/${complaintId}/priority`, { priority }),
    onSuccess: (updatedDetail) => {
      // The response IS the complete, authoritative {complaint, targets}
      // state -- write it straight into the cache. No refetch, no
      // invalidation of anything else (Dashboard, notifications, other
      // complaints all remain untouched), and this is the ONLY component
      // that re-renders.
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setEditing(false);
    },
  });

  if (!editing) {
    return (
      <div className="priority-display">
        <PriorityBadge priority={currentPriority} />
        <button className="chip-btn" onClick={() => { setSelected(currentPriority); setEditing(true); }}>
          <Pencil size={11} /> Change
        </button>
      </div>
    );
  }

  return (
    <div className="priority-editor">
      <select value={selected} onChange={(e) => setSelected(e.target.value)}>
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>{p}</option>
        ))}
      </select>
      <button
        className="btn-primary"
        disabled={mutation.isPending || selected === currentPriority}
        onClick={() => mutation.mutate(selected)}
      >
        {mutation.isPending ? "Saving…" : "Save"}
      </button>
      <button className="btn-secondary" onClick={() => setEditing(false)} disabled={mutation.isPending}>
        Cancel
      </button>
      {mutation.isError && <div className="alert alert-error">{String(mutation.error)}</div>}
    </div>
  );
}

const PLATFORMS = ["website", "telegram", "android", "ios", "other"] as const;

function EditWorkItemEditor({ complaintId, target }: { complaintId: string; target: WorkItem }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [platform, setPlatform] = useState(target.platform);
  const [targetName, setTargetName] = useState(target.target_name);
  const [targetUrl, setTargetUrl] = useState(target.target_url ?? "");
  const [targetDate, setTargetDate] = useState(target.created_at ? target.created_at.slice(0, 10) : "");

  const mutation = useMutation({
    mutationFn: () =>
      apiPatch<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}`, {
        platform, target_name: targetName, target_url: targetUrl.trim() || null, target_date: targetDate || undefined,
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setEditing(false);
    },
  });

  function openEditor() {
    // Re-seed from the CURRENT stored values every time editing opens --
    // never from whatever was left in the form from a prior open/cancel.
    setPlatform(target.platform);
    setTargetName(target.target_name);
    setTargetUrl(target.target_url ?? "");
    setTargetDate(target.created_at ? target.created_at.slice(0, 10) : "");
    setEditing(true);
  }

  if (!editing) {
    return (
      <button className="chip-btn" onClick={openEditor}>
        <Pencil size={11} /> Edit
      </button>
    );
  }

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6, minWidth: 220 }}>
      <label className="info-label" style={{ marginBottom: -4 }}>
        Platform
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} style={{ display: "block", marginTop: 3 }}>
          {PLATFORMS.map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <label className="info-label" style={{ marginBottom: -4 }}>
        Target Name
        <input type="text" value={targetName} onChange={(e) => setTargetName(e.target.value)} style={{ display: "block", marginTop: 3, width: "100%" }} />
      </label>
      <label className="info-label" style={{ marginBottom: -4 }}>
        Target URL (optional)
        <input type="text" value={targetUrl} onChange={(e) => setTargetUrl(e.target.value)} placeholder="https://…" style={{ display: "block", marginTop: 3, width: "100%" }} />
      </label>
      <label className="info-label" style={{ marginBottom: -4 }}>
        Work Item Date
        <input type="date" value={targetDate} onChange={(e) => setTargetDate(e.target.value)} style={{ display: "block", marginTop: 3 }} />
      </label>
      <div style={{ display: "flex", gap: 6 }}>
        <button className="btn-primary" disabled={mutation.isPending || !targetName.trim()} onClick={() => mutation.mutate()}>
          {mutation.isPending ? "Saving…" : "Save"}
        </button>
        <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setEditing(false)}>
          Cancel
        </button>
      </div>
      {mutation.isError && <span style={{ color: "var(--danger)", fontSize: 12 }}>{String(mutation.error)}</span>}
    </div>
  );
}

function WorkItemPriorityEditor({ complaintId, target }: { complaintId: string; target: WorkItem }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [selected, setSelected] = useState<string>(target.priority);

  const mutation = useMutation({
    mutationFn: (priority: string) =>
      apiPatch<{ id: string; priority: string }>(`/complaints/${complaintId}/targets/${target.id}/priority`, { priority }),
    onSuccess: (result) => {
      // This endpoint returns only {id, priority} (unlike the complaint
      // priority endpoint), so update just this one target within the
      // cached list -- an actual targeted, granular update, not a
      // wholesale cache replacement.
      queryClient.setQueryData<ComplaintDetail>(["complaint", complaintId], (prev) => {
        if (!prev) return prev;
        return {
          ...prev,
          targets: prev.targets.map((t) => (t.id === result.id ? { ...t, priority: result.priority as WorkItem["priority"] } : t)),
        };
      });
      setEditing(false);
    },
  });

  if (!editing) {
    return (
      <span onClick={() => { setSelected(target.priority); setEditing(true); }} className="clickable-badge">
        <PriorityBadge priority={target.priority} />
      </span>
    );
  }

  return (
    <div className="inline-editor">
      <select value={selected} onChange={(e) => setSelected(e.target.value)}>
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>{p}</option>
        ))}
      </select>
      <button disabled={mutation.isPending} onClick={() => mutation.mutate(selected)}><Check size={13} /></button>
      <button disabled={mutation.isPending} onClick={() => setEditing(false)}><X size={13} /></button>
    </div>
  );
}

function DeleteWorkItemButton({ complaintId, target }: { complaintId: string; target: WorkItem }) {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);

  const mutation = useMutation({
    mutationFn: () => apiDelete<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}`),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setConfirming(false);
    },
  });

  if (!confirming) {
    return (
      <button className="chip-btn chip-btn-danger" onClick={() => setConfirming(true)}>
        <Trash2 size={11} /> Delete
      </button>
    );
  }

  return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
      <span style={{ fontSize: 12 }}>Remove this Work Item?</span>
      <button className="btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        {mutation.isPending ? "Removing…" : "Confirm"}
      </button>
      <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setConfirming(false)}>
        Cancel
      </button>
      {mutation.isError && <span style={{ color: "var(--danger)", fontSize: 12 }}>{String(mutation.error)}</span>}
    </span>
  );
}

/** Soft-delete only, per the backend (repository.delete_complaint) --
 * reversible via POST /complaints/{id}/restore, which isn't wired up in
 * this UI since it wasn't asked for, but the data itself is never
 * actually gone. Cascades to every Work Item on the complaint, same as
 * the backend already does on its own. */
function DeleteComplaintButton({ complaintId }: { complaintId: string }) {
  const navigate = useNavigate();
  const [confirming, setConfirming] = useState(false);

  const mutation = useMutation({
    mutationFn: () => apiDelete<{ id: string }>(`/complaints/${complaintId}`),
    onSuccess: () => navigate("/complaints"),
  });

  if (!confirming) {
    return (
      <button className="chip-btn chip-btn-danger" onClick={() => setConfirming(true)}>
        <Trash2 size={11} /> Delete Complaint
      </button>
    );
  }

  return (
    <span style={{ display: "inline-flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
      <span style={{ fontSize: 12 }}>Delete this entire complaint and all its Work Items?</span>
      <button className="btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        {mutation.isPending ? "Deleting…" : "Confirm Delete"}
      </button>
      <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setConfirming(false)}>
        Cancel
      </button>
      {mutation.isError && <span style={{ color: "var(--danger)", fontSize: 12 }}>{String(mutation.error)}</span>}
    </span>
  );
}

interface NotAvailableImpact {
  complaint_number: string;
  total_work_items: number;
  already_completed: number;
  already_report_linked: number;
}

/** Marks EVERY active Work Item on the complaint Not Available in one
 * step (repository.mark_complaint_not_available) -- this is exactly what
 * makes the complaint-level action meaningful; it was never a separate
 * "also remember to update the Work Items" step. Fetches the existing
 * not-available-impact preview first so a stronger warning shows when
 * some Work Items are already completed or already have a report --
 * that backend endpoint existed already but had no caller until now. */
function MarkComplaintNotAvailableButton({ complaintId }: { complaintId: string }) {
  const queryClient = useQueryClient();
  const [impact, setImpact] = useState<NotAvailableImpact | null>(null);
  const [loadingImpact, setLoadingImpact] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function startConfirm() {
    setError(null);
    setLoadingImpact(true);
    try {
      const result = await apiGet<NotAvailableImpact>(`/complaints/${complaintId}/not-available-impact`);
      setImpact(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to check impact.");
    } finally {
      setLoadingImpact(false);
    }
  }

  const mutation = useMutation({
    mutationFn: () => apiPost<ComplaintDetail>(`/complaints/${complaintId}/mark-not-available`),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setImpact(null);
    },
  });

  if (!impact) {
    return (
      <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
        <button className="chip-btn chip-btn-danger" disabled={loadingImpact} onClick={startConfirm}>
          <AlertTriangle size={11} /> {loadingImpact ? "Checking…" : "Mark Whole Complaint Not Available"}
        </button>
        {error && <span style={{ color: "var(--danger)", fontSize: 12 }}>{error}</span>}
      </span>
    );
  }

  return (
    <span style={{ display: "inline-flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
      <span style={{ fontSize: 12 }}>
        This sets all {impact.total_work_items} Work Item(s) to Not Available.
        {(impact.already_completed > 0 || impact.already_report_linked > 0) && (
          <strong style={{ color: "var(--danger)" }}>
            {" "}{impact.already_completed} already Completed and {impact.already_report_linked} already have a report
            — their status will still change, but their reports are kept, not deleted.
          </strong>
        )}
      </span>
      <button className="btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        {mutation.isPending ? "Updating…" : "Confirm"}
      </button>
      <button className="btn-secondary" disabled={mutation.isPending} onClick={() => setImpact(null)}>
        Cancel
      </button>
      {mutation.isError && <span style={{ color: "var(--danger)", fontSize: 12 }}>{String(mutation.error)}</span>}
    </span>
  );
}

/** Plain-text read of the Investigation Result -- used only inside the
 * hover preview, which is deliberately non-interactive (see
 * WorkItemDetailsCell). The actual editable version lives in
 * InvestigationResultEditor, used inside the click-opened modal. */
function investigationResultLabel(t: WorkItem): string {
  if (!t.website_status) return "Not yet checked";
  if (t.website_status === "other") return `Other${t.not_available_reason ? ` — ${t.not_available_reason}` : ""}`;
  return t.website_status === "not_available" ? "Not Available" : "Available";
}

/** Consolidates every secondary field that used to be its own table column
 * (Availability, Priority, Age, Remarks, Investigation Result, Edit,
 * Delete) into one control per row: hovering shows a quick READ-ONLY
 * preview card, clicking opens a full modal with the real editors.
 *
 * Deliberately not "hover reveals the editors themselves" -- Priority,
 * Remarks, and Investigation Result are live dropdowns/forms with Save
 * buttons, and Delete is destructive. A CSS/JS hover popover dismisses
 * the instant the pointer drifts off it while moving toward those
 * controls, and hover has no equivalent on touch devices at all -- so an
 * editable hover card would actively fight the person trying to use it,
 * on both fronts. Click-to-open avoids all of that; the hover preview is
 * a fast, safe glance for read-only browsing only. */
function WorkItemDetailsCell({
  complaintId, target, canReassign, canEditPriority, canManageActions, currentUserId,
}: {
  complaintId: string;
  target: WorkItem;
  canReassign: boolean;
  canEditPriority: boolean;
  canManageActions: boolean;
  currentUserId: string | undefined;
}) {
  const [open, setOpen] = useState(false);
  const [hovering, setHovering] = useState(false);
  const navigate = useNavigate();
  const canEditThisItem = canEditPriority || target.assigned_to_user_id === currentUserId;

  return (
    <div className="details-cell" onMouseEnter={() => setHovering(true)} onMouseLeave={() => setHovering(false)}>
      <button className="manage-btn" onClick={() => setOpen(true)}>
        <SlidersHorizontal size={14} /> Details
      </button>

      {hovering && !open && (
        <div className="hover-preview" role="tooltip">
          {target.platform === "website" && (
            <div className="hover-preview-row">
              <span className="hover-preview-label">Availability</span>
              <AvailabilityBadge status={target.availability_status} />
            </div>
          )}
          <div className="hover-preview-row">
            <span className="hover-preview-label">Priority</span>
            <PriorityBadge priority={target.priority} />
          </div>
          <div className="hover-preview-row">
            <span className="hover-preview-label">Age</span>
            <span>{agingBadge(target)}</span>
          </div>
          <div className="hover-preview-row">
            <span className="hover-preview-label">Remarks</span>
            <span>{target.remarks || "—"}</span>
          </div>
          <div className="hover-preview-row">
            <span className="hover-preview-label">Investigation Result</span>
            <span>{investigationResultLabel(target)}</span>
          </div>
          <div className="hover-preview-hint">Click for full details &amp; editing</div>
        </div>
      )}

      {open && (
        <div className="modal-overlay" onClick={() => setOpen(false)}>
          <div className="modal-panel" onClick={(e) => e.stopPropagation()}>
            <div className="modal-header">
              <span className="modal-title">
                {platformMeta(target.platform).icon}
                <TargetLink url={target.target_url} platform={target.platform} fallbackLabel={target.target_name} />
              </span>
              <button className="modal-close-btn" onClick={() => setOpen(false)} title="Close">
                <X size={16} />
              </button>
            </div>

            <div className="modal-body">
              {target.related_occurrences.length > 0 && (
                <div className="modal-field">
                  <span className="modal-field-label">Repeated / Related Complaints</span>
                  <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
                    {target.related_occurrences.map((occ) => (
                      <button
                        key={occ.target_id}
                        className="link-button"
                        style={{ color: "var(--danger)", fontWeight: 600 }}
                        onClick={() => navigate(`/complaints/${occ.complaint_id}`)}
                        title={occ.target_name}
                      >
                        Complaint {occ.complaint_number}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div style={{ display: "flex", gap: 24, flexWrap: "wrap" }}>
                <div className="modal-field">
                  <span className="modal-field-label">Status</span>
                  <StatusBadge status={target.status} />
                </div>
                {target.platform === "website" && (
                  <div className="modal-field">
                    <span className="modal-field-label">Availability</span>
                    <AvailabilityBadge status={target.availability_status} />
                  </div>
                )}
                <div className="modal-field">
                  <span className="modal-field-label">Priority</span>
                  {canEditPriority
                    ? <WorkItemPriorityEditor complaintId={complaintId} target={target} />
                    : <PriorityBadge priority={target.priority} />}
                </div>
                <div className="modal-field">
                  <span className="modal-field-label">Age</span>
                  {agingBadge(target)}
                </div>
              </div>

              <div className="modal-field">
                <span className="modal-field-label">Remarks</span>
                {canEditPriority
                  ? <RemarksEditor complaintId={complaintId} target={target} />
                  : <span>{target.remarks || "—"}</span>}
              </div>

              <div className="modal-field">
                <span className="modal-field-label">Investigation Result</span>
                {canEditThisItem ? <InvestigationResultEditor complaintId={complaintId} target={target} /> : investigationResultLabel(target)}
              </div>
            </div>

            <div className="modal-footer" style={!canManageActions ? { justifyContent: "flex-end" } : undefined}>
              {canManageActions && (
                <div style={{ display: "flex", gap: 8 }}>
                  {canEditThisItem && <EditWorkItemEditor complaintId={complaintId} target={target} />}
                  {canReassign && <DeleteWorkItemButton complaintId={complaintId} target={target} />}
                </div>
              )}
              <button className="btn-secondary" onClick={() => setOpen(false)}>Close</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function ReportLinkEditor({
  complaintId, target, canEdit, siblingTargetsWithReports, eligibleLinkWorkItems,
}: {
  complaintId: string; target: WorkItem; canEdit: boolean;
  siblingTargetsWithReports: WorkItem[]; eligibleLinkWorkItems: WorkItem[];
}) {
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"closed" | "new" | "link-existing">("closed");
  const [url, setUrl] = useState(target.report_link?.google_doc_url ?? "");
  const [openError, setOpenError] = useState<string | null>(null);
  const [showLinkWorkItems, setShowLinkWorkItems] = useState(false);
  const [selectedLinkIds, setSelectedLinkIds] = useState<Set<string>>(new Set());

  function toggleLinkId(id: string) {
    setSelectedLinkIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  function handleViewReport(googleDocUrl: string) {
    window.open(googleDocUrl, "_blank", "noopener,noreferrer");
  }

  // A report linked via "Link Existing Report" (target.report_document_id)
  // is a real, already-indexed Report Intelligence document -- openable
  // through the exact same secure file-viewing flow the Report
  // Intelligence page itself uses, not a separate/duplicate mechanism.
  async function handleViewIntelDocument(reportDocumentId: string) {
    setOpenError(null);
    try {
      await viewReportIntelligenceDocument(reportDocumentId);
    } catch (err) {
      setOpenError(err instanceof Error ? err.message : "Failed to open report.");
    }
  }

  // Existing "submit a new report" flow -- now also carries along
  // "Link Work Items" picks (other Work Items on THIS complaint,
  // assigned to the same person submitting) so ONE submission covers
  // all of them -- never a second report record, never four separate
  // submissions of the same Google Doc link.
  const newReportMutation = useMutation({
    mutationFn: () =>
      apiPut<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}/report-link`, {
        google_doc_url: url,
        submission_date: localDateIso(),
        additional_target_ids: selectedLinkIds.size > 0 ? Array.from(selectedLinkIds) : undefined,
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setMode("closed");
      setSelectedLinkIds(new Set());
      setShowLinkWorkItems(false);
    },
  });

  if (!canEdit) {
    if (target.report_link) {
      return (
        <div className="report-status-row">
          <span className="report-status-dot" />
          <a className="report-status-text" href={target.report_link.google_doc_url} target="_blank" rel="noreferrer" style={{ color: "var(--accent)", display: "inline-flex", alignItems: "center", gap: 4 }}>
            <FileText size={11} /> Report
          </a>
        </div>
      );
    }
    if (target.has_report && target.report_document_id) {
      // Linked via "Link Existing Report" -- opens through the same
      // secure Report Intelligence file-viewing flow as the Report
      // Intelligence page itself, not a dead end.
      return (
        <div className="report-cell">
          <div className="report-status-row">
            <span className="report-status-dot" />
            <span className="report-status-text">{target.report_name ?? "Linked report"}</span>
          </div>
          <button className="report-btn" onClick={() => handleViewIntelDocument(target.report_document_id!)}>
            <Eye size={12} /> View Report
          </button>
          {openError && <span style={{ color: "var(--danger)", fontSize: 11.5 }}>{openError}</span>}
        </div>
      );
    }
    return (
      <div className="report-status-row">
        <span className="report-status-dot report-status-dot-muted" />
        <span className="report-status-text">No report</span>
      </div>
    );
  }

  if (mode === "closed") {
    const hasReport = Boolean(target.report_link);
    const hasIntelReport = !hasReport && target.has_report && target.report_document_id;

    return (
      <div className="report-cell">
        <div className="report-status-row">
          <span className={`report-status-dot${hasReport || hasIntelReport ? "" : " report-status-dot-muted"}`} />
          <span className="report-status-text">
            {hasReport
              ? "Report available"
              : hasIntelReport
                ? `${target.report_name ?? "Linked report"} (via Report Repository)`
                : "No report yet"}
          </span>
        </div>
        <div className="report-action-row">
          {hasReport && (
            <button
              className="report-btn"
              onClick={() => handleViewReport(target.report_link!.google_doc_url)}
            >
              <Eye size={12} /> View Report
            </button>
          )}
          {hasIntelReport && (
            <button className="report-btn" onClick={() => handleViewIntelDocument(target.report_document_id!)}>
              <Eye size={12} /> View Report
            </button>
          )}
          <button className="chip-btn" title={hasReport ? "Submit a replacement report" : "Submit a new report"} onClick={() => setMode("new")}>
            <Send size={11} /> Submit Report
          </button>
          <button className="chip-btn" title="Link a report that already exists elsewhere in the system" onClick={() => setMode("link-existing")}>
            <Link2 size={11} /> Link Existing
          </button>
        </div>
        {openError && <span style={{ color: "var(--danger)", fontSize: 11.5 }}>{openError}</span>}
      </div>
    );
  }

  if (mode === "link-existing") {
    return (
      <LinkExistingReportModal
        complaintId={complaintId}
        target={target}
        siblingTargetsWithReports={siblingTargetsWithReports}
        onClose={() => setMode("closed")}
        onLinked={(updatedDetail) => {
          queryClient.setQueryData(["complaint", complaintId], updatedDetail);
          setMode("closed");
        }}
        onSwitchToNew={() => setMode("new")}
      />
    );
  }

  return (
    <div className="inline-editor" style={{ flexDirection: "column", alignItems: "flex-start", gap: 8 }}>
      <div style={{ display: "flex", gap: 6 }}>
        <input type="text" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="Google Doc URL" style={{ width: 180 }} />
        <button disabled={newReportMutation.isPending || !url.trim()} onClick={() => newReportMutation.mutate()}>Save</button>
        <button disabled={newReportMutation.isPending} onClick={() => setMode("closed")}><X size={13} /></button>
      </div>
      {/* Switching straight to Link Existing without losing the fact that
          this Work Item needs a report resolved one way or the other --
          previously the only way out of this box was Cancel, which hid
          Link Existing entirely until you closed this first. */}
      <button className="link-button" disabled={newReportMutation.isPending} onClick={() => setMode("link-existing")}>
        <Link2 size={11} /> Link Existing instead
      </button>

      {eligibleLinkWorkItems.length > 0 && (
        <div style={{ width: "100%" }}>
          <button className="link-button" onClick={() => setShowLinkWorkItems((v) => !v)}>
            <Users size={11} /> Link Work Items{selectedLinkIds.size > 0 ? ` (${selectedLinkIds.size} selected)` : ""}
            {showLinkWorkItems ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
          </button>
          {showLinkWorkItems && (
            <div style={{ marginTop: 6, padding: "8px 10px", border: "1px solid var(--border)", borderRadius: 6 }}>
              <p className="text-muted" style={{ fontSize: 11.5, margin: "0 0 6px" }}>
                This same report also covers (only your own Work Items on this complaint are listed):
              </p>
              {eligibleLinkWorkItems.map((t) => (
                <label key={t.id} className="filter-chip" style={{ display: "flex", marginBottom: 4 }}>
                  <input type="checkbox" checked={selectedLinkIds.has(t.id)} onChange={() => toggleLinkId(t.id)} />
                  <span style={{ marginLeft: 6 }}>{t.target_name} ({platformMeta(t.platform).label})</span>
                </label>
              ))}
              {selectedLinkIds.size > 0 && (
                <p className="text-muted" style={{ fontSize: 11.5, margin: "6px 0 0" }}>
                  {selectedLinkIds.size} work item{selectedLinkIds.size === 1 ? "" : "s"} selected
                </p>
              )}
            </div>
          )}
        </div>
      )}
      {newReportMutation.isError && <span className="alert alert-error" style={{ margin: 0, padding: 4 }}>{String(newReportMutation.error)}</span>}
    </div>
  );
}

function LinkExistingReportModal({
  complaintId, target, siblingTargetsWithReports, onClose, onLinked, onSwitchToNew,
}: {
  complaintId: string; target: WorkItem; siblingTargetsWithReports: WorkItem[];
  onClose: () => void; onLinked: (detail: ComplaintDetail) => void; onSwitchToNew: () => void;
}) {
  const [query, setQuery] = useState(target.target_name);
  const [submittedQuery, setSubmittedQuery] = useState("");
  const [selectedReportId, setSelectedReportId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { data, isFetching } = useQuery({
    queryKey: ["report-intelligence-search-for-link", submittedQuery],
    queryFn: () => apiGet<{ items: { id: string; report_name: string; complaint_number: string | null; platform: string; file_path: string }[] }>(
      "/prototype/report-intelligence/search", { query: submittedQuery },
    ),
    enabled: submittedQuery.length >= 2,
  });

  const linkMutation = useMutation({
    // Never creates or modifies a report -- only sets the reference
    // (report_document_id) from an existing Report Intelligence document
    // onto this Work Item. The report's own content/metadata is
    // untouched; only the relationship changes.
    mutationFn: () =>
      apiPut<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}/report-reference`, {
        report_document_id: selectedReportId,
      }),
    onSuccess: onLinked,
    onError: (err) => setError(err instanceof Error ? err.message : "Failed to link report."),
  });

  const results = data?.items ?? [];

  // Same document may already be referenced by more than one sibling
  // Work Item -- show each distinct report_document_id once, naming
  // whichever Work Item it's under, not once per Work Item that has it.
  const seenDocumentIds = new Set<string>();
  const sameComplaintReports = siblingTargetsWithReports.filter((t) => {
    if (!t.report_document_id || seenDocumentIds.has(t.report_document_id)) return false;
    seenDocumentIds.add(t.report_document_id);
    return true;
  });

  return (
    <div className="info-grid" style={{ display: "block", marginBottom: 8 }}>
      {sameComplaintReports.length > 0 && (
        <>
          <p className="info-label" style={{ marginBottom: 6 }}>Link to a report already on this complaint</p>
          {sameComplaintReports.map((t) => (
            <label key={t.report_document_id} className="filter-chip" style={{ display: "flex", marginBottom: 6 }}>
              <input
                type="radio" name="report-pick"
                checked={selectedReportId === t.report_document_id}
                onChange={() => setSelectedReportId(t.report_document_id)}
              />
              <span style={{ marginLeft: 6 }}>
                {t.report_name ?? "Report"} — via <strong>{t.target_name}</strong> ({platformMeta(t.platform).label})
              </span>
            </label>
          ))}
          <p className="info-label" style={{ margin: "12px 0 6px" }}>Or search reports elsewhere in the system</p>
        </>
      )}
      <p className="info-label" style={{ marginBottom: 6 }}>Search existing reports (by complaint number, channel/target name, or keyword)</p>
      <div style={{ display: "flex", gap: 6 }}>
        <input
          type="text" value={query} onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && setSubmittedQuery(query.trim())}
          style={{ flex: 1 }}
        />
        <button className="btn-secondary" onClick={() => setSubmittedQuery(query.trim())} disabled={query.trim().length < 2}>
          Search
        </button>
      </div>

      {isFetching && <div className="text-muted" style={{ fontSize: 12, marginTop: 6 }}>Searching…</div>}
      {submittedQuery && !isFetching && results.length === 0 && (
        <div className="text-muted" style={{ fontSize: 12, marginTop: 6 }}>No matching reports found.</div>
      )}

      {results.map((r) => (
        <label key={r.id} className="filter-chip" style={{ display: "flex", marginTop: 6 }}>
          <input type="radio" name="report-pick" checked={selectedReportId === r.id} onChange={() => setSelectedReportId(r.id)} />
          <span style={{ marginLeft: 6 }}>
            {r.report_name} — {r.complaint_number ?? "no complaint #"} ({platformMeta(r.platform).label})
          </span>
        </label>
      ))}

      <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
        <button
          className="btn-primary" disabled={!selectedReportId || linkMutation.isPending}
          onClick={() => linkMutation.mutate()}
        >
          {linkMutation.isPending ? "Linking…" : "Link Report"}
        </button>
        <button className="btn-secondary" onClick={onClose} disabled={linkMutation.isPending}>Cancel</button>
        <button className="link-button" onClick={onSwitchToNew} disabled={linkMutation.isPending}>
          <Send size={11} /> Submit a new report instead
        </button>
      </div>
      {error && <div className="alert alert-error" style={{ marginTop: 8 }}>{error}</div>}
    </div>
  );
}


function InvestigationResultEditor({ complaintId, target }: { complaintId: string; target: WorkItem }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [websiteStatus, setWebsiteStatus] = useState<"available" | "not_available" | "other">(target.website_status ?? "available");
  const [reason, setReason] = useState(target.not_available_reason ?? "");

  const mutation = useMutation({
    mutationFn: () =>
      apiPatch<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}`, {
        website_status: websiteStatus,
        not_available_reason: websiteStatus === "other" ? reason : undefined,
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setEditing(false);
    },
  });

  const currentLabel = target.website_status
    ? target.website_status === "other" ? "Other" : target.website_status === "not_available" ? "Not Available" : "Available"
    : null;

  if (!editing) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 4, alignItems: "flex-start" }}>
        {currentLabel && (
          <span className="text-muted" style={{ fontSize: 12 }}>
            Result: <strong style={{ color: "var(--text)" }}>{currentLabel}</strong>
            {target.website_status === "other" && target.not_available_reason && (
              <span> — {target.not_available_reason}</span>
            )}
          </span>
        )}
        <button
          className="chip-btn"
          onClick={() => {
            // Re-seed from the CURRENT stored values every time editing
            // opens -- not fixed defaults -- so re-opening this editor
            // never silently discards what's already there.
            setWebsiteStatus(target.website_status ?? "available");
            setReason(target.not_available_reason ?? "");
            setEditing(true);
          }}
        >
          <Pencil size={11} /> Update result
        </button>
      </div>
    );
  }

  return (
    <div className="inline-editor">
      <select value={websiteStatus} onChange={(e) => setWebsiteStatus(e.target.value as "available" | "not_available" | "other")}>
        <option value="available">Available</option>
        <option value="not_available">Not Available</option>
        <option value="other">Other</option>
      </select>
      {websiteStatus === "other" && (
        <input type="text" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (required)" />
      )}
      <button
        disabled={mutation.isPending || (websiteStatus === "other" && !reason.trim())}
        onClick={() => mutation.mutate()}
      >
        Save
      </button>
      <button disabled={mutation.isPending} onClick={() => setEditing(false)}><X size={13} /></button>
      {mutation.isError && <span className="alert alert-error" style={{ margin: 0, padding: 4 }}>{String(mutation.error)}</span>}
    </div>
  );
}

function RemarksEditor({ complaintId, target }: { complaintId: string; target: WorkItem }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(target.remarks ?? "");

  const mutation = useMutation({
    mutationFn: (remarks: string) =>
      apiPatch<{ id: string; remarks: string | null }>(`/complaints/${complaintId}/targets/${target.id}/remarks`, { remarks: remarks || null }),
    onSuccess: (result) => {
      // Same targeted-merge pattern as priority: never touches status,
      // never touches priority, never refetches the rest of the page.
      queryClient.setQueryData<ComplaintDetail>(["complaint", complaintId], (prev) => {
        if (!prev) return prev;
        return { ...prev, targets: prev.targets.map((t) => (t.id === result.id ? { ...t, remarks: result.remarks } : t)) };
      });
      setEditing(false);
    },
  });

  if (!editing) {
    return (
      <span onClick={() => { setText(target.remarks ?? ""); setEditing(true); }} className="clickable-text">
        {target.remarks || <span className="text-muted">Add remarks…</span>}
      </span>
    );
  }

  return (
    <div className="inline-editor">
      <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} />
      <button disabled={mutation.isPending} onClick={() => mutation.mutate(text)}>Save</button>
      <button disabled={mutation.isPending} onClick={() => setEditing(false)}>Cancel</button>
    </div>
  );
}

function BulkImportPanel({ complaintId }: { complaintId: string }) {
  const queryClient = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [pastedText, setPastedText] = useState("");
  const [pdfFile, setPdfFile] = useState<File | null>(null);
  // Which input the CURRENT preview/commit came from -- Commit must
  // resubmit the same source (re-uploading the PDF, not "the text",
  // since a PDF was never turned into pasted text the user can see or
  // edit) rather than assuming text every time.
  const [source, setSource] = useState<"text" | "pdf">("text");
  const [preview, setPreview] = useState<BulkAddPreviewResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingPreview, setLoadingPreview] = useState(false);

  // Matches exactly what the working Streamlit app calls: POST
  // /complaints/{id}/targets/bulk with a plain `text` field and
  // `preview=true` -- confirmed by reading its actual source rather than
  // assuming. This replaces an earlier, unnecessarily complex version
  // that wrapped pasted text as a fake CSV file to use a DIFFERENT
  // endpoint (bulk-import/preview) that Streamlit's working UI never
  // actually used for this flow.
  async function runPreview() {
    if (!pastedText.trim()) return;
    setError(null);
    setLoadingPreview(true);
    try {
      const result = await apiPost<BulkAddPreviewResponse>(
        `/complaints/${complaintId}/targets/bulk?preview=true`, { text: pastedText.trim() },
      );
      setPreview(result);
      setSource("text");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed.");
    } finally {
      setLoadingPreview(false);
    }
  }

  // Same parsing/classification/duplicate-detection pipeline as pasted
  // text -- the PDF's extracted text is handed to the exact same
  // backend function, never a second implementation. Only how the text
  // gets there differs (a file upload instead of a text field).
  async function runPreviewFromPdf() {
    if (!pdfFile) return;
    setError(null);
    setLoadingPreview(true);
    try {
      const formData = new FormData();
      formData.append("file", pdfFile);
      const result = await apiPostFormData<BulkAddPreviewResponse>(
        `/complaints/${complaintId}/targets/bulk-from-pdf?preview=true`, formData,
      );
      setPreview(result);
      setSource("pdf");
    } catch (err) {
      setError(err instanceof Error ? err.message : "PDF preview failed.");
    } finally {
      setLoadingPreview(false);
    }
  }

  const [completedSummary, setCompletedSummary] = useState<BulkAddSummary | null>(null);

  const commitMutation = useMutation({
    mutationFn: () => {
      if (source === "pdf" && pdfFile) {
        const formData = new FormData();
        formData.append("file", pdfFile);
        return apiPostFormData<ComplaintDetail & { summary: BulkAddSummary }>(
          `/complaints/${complaintId}/targets/bulk-from-pdf?preview=false`, formData,
        );
      }
      return apiPost<ComplaintDetail & { summary: BulkAddSummary }>(
        `/complaints/${complaintId}/targets/bulk?preview=false`, { text: pastedText.trim() },
      );
    },
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setCompletedSummary(updatedDetail.summary);
      setPreview(null);
      setPastedText("");
      setPdfFile(null);
    },
  });

  if (completedSummary) {
    return (
      <div className="info-grid" style={{ marginBottom: 16, display: "block" }}>
        <p style={{ fontWeight: 600, marginBottom: 4 }}>Bulk Parse Completed</p>
        <p className="text-muted" style={{ fontSize: 13, lineHeight: 1.7, marginBottom: 8 }}>
          Links detected: <strong>{completedSummary.total_submitted}</strong><br />
          Existing Work Items skipped: <strong>{completedSummary.already_existing}</strong><br />
          Duplicate links in input: <strong>{completedSummary.duplicate_in_input}</strong><br />
          New Work Items created: <strong>{completedSummary.created}</strong>
        </p>
        <button className="btn-secondary" onClick={() => { setCompletedSummary(null); setExpanded(false); }}>
          Done
        </button>
      </div>
    );
  }

  if (!expanded) {
    return (
      <button className="btn-secondary" onClick={() => setExpanded(true)} style={{ marginBottom: 12 }}>
        <ClipboardList size={13} /> Bulk Add (paste links)
      </button>
    );
  }

  return (
    <div className="info-grid" style={{ marginBottom: 16, display: "block" }}>
      {!preview ? (
        <>
          <p className="info-label" style={{ marginBottom: 6 }}>Paste one link per line (Telegram, website, etc.)</p>
          <textarea
            value={pastedText} onChange={(e) => setPastedText(e.target.value)} rows={6} style={{ width: "100%" }}
            placeholder={"https://t.me/example_channel\nhttps://example.com"}
          />
          <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
            <button className="btn-primary" onClick={runPreview} disabled={loadingPreview || !pastedText.trim()}>
              {loadingPreview ? "Parsing…" : "Preview / Parse"}
            </button>
            <button className="btn-secondary" onClick={() => { setExpanded(false); setPdfFile(null); }}>Cancel</button>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: 10, margin: "14px 0" }}>
            <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
            <span className="text-faint" style={{ fontSize: 11.5 }}>OR</span>
            <div style={{ flex: 1, height: 1, background: "var(--border)" }} />
          </div>

          <p className="info-label" style={{ marginBottom: 6 }}>Upload a PDF (links found anywhere in the text, including inside sentences)</p>
          <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
            <input
              type="file" accept="application/pdf"
              onChange={(e) => setPdfFile(e.target.files?.[0] ?? null)}
            />
            <button className="btn-primary" onClick={runPreviewFromPdf} disabled={loadingPreview || !pdfFile}>
              {loadingPreview ? "Reading PDF…" : "Preview / Parse PDF"}
            </button>
          </div>
          {error && <div className="alert alert-error" style={{ marginTop: 8 }}>{error}</div>}
        </>
      ) : (
        <>
          <p style={{ fontWeight: 600, marginBottom: 4 }}>Bulk Parse Results</p>
          <p className="text-muted" style={{ fontSize: 13, lineHeight: 1.7, marginBottom: 8 }}>
            Total links found: <strong>{preview.summary.total_submitted}</strong><br />
            Already existing on this complaint: <strong>{preview.summary.already_existing}</strong><br />
            Duplicate within this paste: <strong>{preview.summary.duplicate_in_input}</strong><br />
            New Work Items to create: <strong>{preview.summary.created}</strong>
            {preview.summary.invalid > 0 && <> · {preview.summary.invalid} invalid</>}
          </p>
          {preview.results.map((r, i) => (
            <div key={i} className="text-muted" style={{ fontSize: 12, marginBottom: 2 }}>
              {r.error ? (
                <span style={{ color: "var(--danger)", display: "inline-flex", alignItems: "center", gap: 4 }}><AlertTriangle size={11} /> {r.target_name || "(unparsed line)"}: {r.error}</span>
              ) : r.classification === "already_existing" ? (
                <span className="text-faint">{platformMeta(r.platform).label} — {r.target_name} (already on this complaint — skipped)</span>
              ) : r.classification === "duplicate_in_input" ? (
                <span className="text-faint">{platformMeta(r.platform).label} — {r.target_name} (repeated in this paste — skipped)</span>
              ) : (
                <span>
                  {platformMeta(r.platform).label} — {r.target_name}
                  {r.classification === "duplicate" && r.duplicate_of_complaint_number &&
                    ` (duplicate of ${r.duplicate_of_complaint_number})`}
                </span>
              )}
            </div>
          ))}
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}>
            <button className="btn-primary" disabled={commitMutation.isPending} onClick={() => commitMutation.mutate()}>
              {commitMutation.isPending ? "Creating…" : `Create ${preview.summary.created} Work Item(s)`}
            </button>
            <button className="btn-secondary" onClick={() => setPreview(null)} disabled={commitMutation.isPending}>
              Back
            </button>
          </div>
          {commitMutation.isError && <div className="alert alert-error" style={{ marginTop: 8 }}>{String(commitMutation.error)}</div>}
        </>
      )}
    </div>
  );
}

function AddWorkItemForm({ complaintId }: { complaintId: string }) {
  const queryClient = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [platform, setPlatform] = useState("website");
  const [targetName, setTargetName] = useState("");
  const [targetUrl, setTargetUrl] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      apiPost<ComplaintDetail>(`/complaints/${complaintId}/targets`, {
        platform, target_name: targetName || null, target_url: targetUrl || null,
      }),
    onSuccess: (updatedDetail) => {
      // Same full-shape response pattern as every other mutation here --
      // write straight into the cache, no refetch of the rest of the page.
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setTargetName("");
      setTargetUrl("");
      setExpanded(false);
    },
  });

  if (!expanded) {
    return (
      <button className="btn-secondary" onClick={() => setExpanded(true)} style={{ marginBottom: 12 }}>
        <Plus size={13} /> Add Work Item
      </button>
    );
  }

  return (
    <div className="info-grid" style={{ marginBottom: 16 }}>
      <div>
        <span className="info-label">Platform</span>
        <select value={platform} onChange={(e) => setPlatform(e.target.value)}>
          <option value="website">Website</option>
          <option value="telegram">Telegram</option>
          <option value="android">Android</option>
          <option value="ios">iOS</option>
          <option value="other">Other</option>
        </select>
      </div>
      <div>
        <span className="info-label">Target Name</span>
        <input type="text" value={targetName} onChange={(e) => setTargetName(e.target.value)} placeholder="Display name" />
      </div>
      <div>
        <span className="info-label">Target URL</span>
        <input type="text" value={targetUrl} onChange={(e) => setTargetUrl(e.target.value)} placeholder="https://…" />
      </div>
      <div className="info-full-width" style={{ display: "flex", gap: 8 }}>
        <button
          className="btn-primary"
          disabled={mutation.isPending || (!targetName.trim() && !targetUrl.trim())}
          onClick={() => mutation.mutate()}
        >
          {mutation.isPending ? "Adding…" : "Add"}
        </button>
        <button className="btn-secondary" onClick={() => setExpanded(false)} disabled={mutation.isPending}>
          Cancel
        </button>
        {mutation.isError && <span className="alert alert-error" style={{ margin: 0 }}>{String(mutation.error)}</span>}
      </div>
    </div>
  );
}

function BulkAssignBar({
  complaintId, targetIds, analysts, onDone,
}: { complaintId: string; targetIds: Set<string>; analysts: { id: string; full_name: string }[]; onDone: () => void }) {
  const queryClient = useQueryClient();
  const [selectedUserId, setSelectedUserId] = useState("");

  const mutation = useMutation({
    mutationFn: () =>
      apiPut<ComplaintDetail>(`/complaints/${complaintId}/targets/bulk-assignment`, {
        target_ids: Array.from(targetIds), assigned_to_user_id: selectedUserId || null,
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      onDone();
    },
  });

  const autoAssignMutation = useMutation({
    mutationFn: () =>
      apiPost<ComplaintDetail>(`/complaints/${complaintId}/targets/auto-assign`, {
        target_ids: Array.from(targetIds),
      }),
    onSuccess: (updatedDetail) => {
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      onDone();
    },
  });

  if (targetIds.size === 0) return null;

  return (
    <div className="alert alert-info" style={{ display: "flex", alignItems: "center", gap: 10 }}>
      <span>{targetIds.size} Work Item(s) selected</span>
      <select value={selectedUserId} onChange={(e) => setSelectedUserId(e.target.value)}>
        <option value="">— Unassigned —</option>
        {analysts.map((a) => (
          <option key={a.id} value={a.id}>{a.full_name}</option>
        ))}
      </select>
      <button className="btn-primary" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        {mutation.isPending ? "Assigning…" : "Assign selected"}
      </button>
      <button className="btn-secondary" disabled={autoAssignMutation.isPending} onClick={() => autoAssignMutation.mutate()}>
        {autoAssignMutation.isPending ? "Assigning…" : "Auto Assign (round robin)"}
      </button>
      {mutation.isError && <span style={{ color: "var(--danger)" }}>{String(mutation.error)}</span>}
      {autoAssignMutation.isError && <span style={{ color: "var(--danger)" }}>{String(autoAssignMutation.error)}</span>}
    </div>
  );
}

function AssignmentEditor({
  complaintId, target, analysts,
}: { complaintId: string; target: WorkItem; analysts: { id: string; full_name: string }[] }) {
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [selectedUserId, setSelectedUserId] = useState(target.assigned_to_user_id ?? "");

  const mutation = useMutation({
    mutationFn: (userId: string | null) =>
      apiPut<ComplaintDetail>(`/complaints/${complaintId}/targets/${target.id}/assignment`, {
        assigned_to_user_id: userId,
      }),
    onSuccess: (updatedDetail) => {
      // Same full-shape response as priority -- write straight into the cache.
      queryClient.setQueryData(["complaint", complaintId], updatedDetail);
      setEditing(false);
    },
  });

  if (!editing) {
    return (
      <span onClick={() => { setSelectedUserId(target.assigned_to_user_id ?? ""); setEditing(true); }} className="clickable-text">
        {target.assigned_to_name ?? "Unassigned"}
      </span>
    );
  }

  return (
    <div className="inline-editor">
      <select value={selectedUserId} onChange={(e) => setSelectedUserId(e.target.value)}>
        <option value="">— Unassigned —</option>
        {analysts.map((a) => (
          <option key={a.id} value={a.id}>{a.full_name}</option>
        ))}
      </select>
      <button disabled={mutation.isPending} onClick={() => mutation.mutate(selectedUserId || null)}><Check size={13} /></button>
      <button disabled={mutation.isPending} onClick={() => setEditing(false)}><X size={13} /></button>
    </div>
  );
}

function agingBadge(item: WorkItem) {
  const aging = item.unassigned_aging ?? item.pending_aging;
  if (!aging) return null;
  const colors: Record<string, string> = {
    unassigned_low: "#9b6fd6", unassigned_medium: "var(--warning)", unassigned_high: "var(--danger)",
    pending_low: "var(--gold)", pending_medium: "var(--warning)", pending_high: "var(--danger)",
  };
  const label = aging.level.startsWith("unassigned") ? "Unassigned" : "Pending";
  return (
    <span className="aging-badge">
      <Circle size={8} fill={colors[aging.level]} color={colors[aging.level]} style={{ marginRight: 4, verticalAlign: 1 }} />
      {label} · {aging.duration}
    </span>
  );
}

// --------------------------------------------------------------------- //
// Reports Overview -- one card per unique report_document_id, never one
// per Work Item. report_document_id is the ONLY thing grouped on (never
// report name, URL, or complaint number) -- it's the real identity of a
// Report Intelligence document, exactly as the backend's own
// WorkItemReport model treats it: many Work Items -> one document.
// --------------------------------------------------------------------- //

interface AggregatedReport {
  /** Stable identity for this card -- report_document_id once ingested
   * (also covers a purely "Link Existing Report" case with no ReportLink
   * at all), otherwise the primary ReportLink's own id so the card still
   * exists and groups correctly from the moment of submission, before
   * any admin has downloaded or ingested anything. */
  groupKey: string;
  reportDocumentId: string | null;
  reportName: string | null;
  // The Work Item that actually went through Submit Report for THIS
  // submission (its own report_link exists and isn't itself a
  // "Link Work Items" rider) -- null if every Work Item in this group
  // got here purely via "Link Existing Report" to a document with no
  // ReportLink of its own on this complaint.
  primaryTarget: WorkItem | null;
  linkedTargets: WorkItem[];
  allTargets: WorkItem[];
}

/** A Work Item's own submission identity before a real report_document_id
 * exists: co_submitted_with_report_link_id when it's a "Link Work Items"
 * rider, otherwise its own report_link.id when it's the actual
 * submission. Returns null for a Work Item with no report_link at all
 * (e.g. one only reachable via "Link Existing Report" once ingested). */
function preIngestionGroupKey(t: WorkItem): string | null {
  if (!t.report_link) return null;
  return t.report_link.co_submitted_with_report_link_id ?? t.report_link.id;
}

function aggregateReportsByDocumentId(targets: WorkItem[]): AggregatedReport[] {
  const groups = new Map<string, WorkItem[]>();
  for (const t of targets) {
    // report_document_id (once ingested) is preferred and always takes
    // priority -- it's the only key that can also pull in a purely
    // "Link Existing Report" Work Item with no report_link of its own.
    // Before ingestion, there's no document id for anyone yet, so the
    // pre-ingestion key (shared by a primary submission and its "Link
    // Work Items" riders) is what groups them instead.
    const key = t.report_document_id ?? preIngestionGroupKey(t);
    if (!key) continue;
    const list = groups.get(key);
    if (list) list.push(t); else groups.set(key, [t]);
  }
  return Array.from(groups.entries()).map(([groupKey, group]) => {
    const primaryTarget = group.find((t) =>
      t.report_link && !t.report_link.co_submitted_with_report_link_id,
    ) ?? null;
    return {
      groupKey,
      reportDocumentId: group.find((t) => t.report_document_id)?.report_document_id ?? null,
      reportName: group.find((t) => t.report_name)?.report_name ?? null,
      primaryTarget,
      linkedTargets: group.filter((t) => t !== primaryTarget),
      allTargets: group,
    };
  });
}

export default function ComplaintDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const navigate = useNavigate();
  const { data, isPending, error } = useComplaintDetail(id!);

  const canEditPriority = user?.role === "admin" || user?.role === "m_admin";
  const canReassign = user?.role === "admin"; // backend restricts /assignment to require_admin -- M-Admin never gets this
  // ONE shared query for the whole page -- the summary block and every
  // work item row read from this same cache entry, so there is never
  // more than one polling loop for a complaint (spec section 11).
  const { data: externalJobs } = useExternalJobs(id!);
  const [externalJobError, setExternalJobError] = useState<string | null>(null);
  const [selectedTargetIds, setSelectedTargetIds] = useState<Set<string>>(new Set());
  const [workItemStatusFilter, setWorkItemStatusFilter] = useState<string[]>([]);
  const [workItemPlatformFilter, setWorkItemPlatformFilter] = useState<string[]>([]);

  // Must be called unconditionally, before any early return below --
  // calling this only on some renders (e.g. skipped while `data` is
  // still loading, then suddenly called once it resolves) is exactly
  // what causes "Rendered more hooks than during the previous render."
  const { data: analysts } = useQuery({
    queryKey: ["analysts"],
    queryFn: () => apiGet<{ id: string; full_name: string }[]>("/users", { role: "analyst", is_active: true }),
    enabled: canReassign, // no point fetching this for anyone who can't use it
  });

  if (isPending) return <LoadingState label="Loading complaint…" />;
  if (error) return <ErrorState title="Unable to load complaint" body="We couldn't retrieve this complaint right now." />;
  if (!data) return <ErrorState title="No data returned" body="This is unexpected — please report it." />;

  const { complaint, targets } = data;

  // Filters affect BOTH the summary/platform-breakdown counts below and
  // the table rows -- selecting "Completed" narrows the whole section to
  // completed Work Items, not just the visible rows, so Total/Completed/
  // etc. always describe what's actually on screen, never the original
  // unfiltered complaint.
  const filteredTargets = targets.filter((t) => {
    const statusOk = workItemStatusFilter.length === 0 || workItemStatusFilter.some((s) =>
      s === "duplicate"
        ? t.investigation_classification === "duplicate"
        : t.status === s && t.investigation_classification !== "duplicate",
    );
    const platformOk = workItemPlatformFilter.length === 0 || workItemPlatformFilter.includes(t.platform);
    return statusOk && platformOk;
  });
  const workItemFiltersActive = workItemStatusFilter.length > 0 || workItemPlatformFilter.length > 0;

  return (
    <div className="page">
      <button className="back-link" onClick={() => navigate("/complaints")}>
        <span className="back-link-arrow" aria-hidden="true">←</span> Back to Complaints
      </button>
      <PageHeader icon={<FileSearch size={22} />} title={`Complaint ${complaint.complaint_number}`} />

      <section className="case-header">
        <div className="case-header-top">
          <div className="case-header-id">
            <StatusBadge status={complaint.status} />
            {complaint.duplicate_of_complaint_id && <PriorityBadge priority="high" />}
          </div>
        </div>
        {complaint.duplicate_of_complaint_id && (
          <div className="alert alert-info" style={{ marginBottom: 14 }}>
            <span className="alert-body">
              Duplicate of{" "}
              <button className="link-button" onClick={() => navigate(`/complaints/${complaint.duplicate_of_complaint_id}`)}>
                {complaint.duplicate_of_complaint_number ?? "View Original Complaint"}
              </button>
            </span>
          </div>
        )}
        <div className="case-header-meta">
          <div className="case-header-field">
            <span className="info-label">Priority</span>
            {canEditPriority ? (
              <PriorityEditor complaintId={complaint.id} currentPriority={complaint.priority} />
            ) : (
              <PriorityBadge priority={complaint.priority} />
            )}
          </div>
          {canReassign ? (
            <ComplaintInfoEditor complaint={complaint} />
          ) : (
            <>
              <div className="case-header-field">
                <span className="info-label">Received</span>
                <span className="info-value">{complaint.received_date ?? "—"}</span>
              </div>
              <div className="case-header-field">
                <span className="info-label">Reference</span>
                {complaint.reference_link ? (
                  <PlainExternalLink url={complaint.reference_link}>
                    <Link2 size={11} style={{ marginRight: 4, verticalAlign: -1 }} /> Complaint Reference
                  </PlainExternalLink>
                ) : (
                  <span className="info-value">None</span>
                )}
              </div>
              <div className="case-header-field"><span className="info-label">Remarks</span><span className="info-value">{complaint.remarks ?? "None"}</span></div>
            </>
          )}
        </div>
        {user?.role === "admin" && (
          <div className="case-header-actions" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
            <MarkComplaintNotAvailableButton complaintId={complaint.id} />
            <DeleteComplaintButton complaintId={complaint.id} />
          </div>
        )}
      </section>

      <section className="work-items">
        <h2 className="section-heading">Work Item Summary</h2>
        <div className="metric-grid" style={{ marginBottom: 16 }}>
          <MetricCard label="Total" value={filteredTargets.length} />
          <MetricCard label="Completed" value={filteredTargets.filter((t) => t.status === "completed" && t.investigation_classification !== "duplicate").length} accent="success" />
          <MetricCard label="Pending" value={filteredTargets.filter((t) => t.status === "pending" && t.investigation_classification !== "duplicate").length} accent="warning" />
          <MetricCard label="Not Available" value={filteredTargets.filter((t) => t.status === "not_available" && t.investigation_classification !== "duplicate").length} accent="danger" />
          <MetricCard label="Unassigned" value={filteredTargets.filter((t) => !t.assigned_to_user_id && t.investigation_classification !== "duplicate").length} />
          <MetricCard label="Duplicate" value={filteredTargets.filter((t) => t.investigation_classification === "duplicate").length} />
          {/* Reports Submitted counts UNIQUE report groups (via the same
              aggregation the Reports section below uses), never Work
              Items with a report -- that's exactly the distinction §19
              requires (1 report linked to 4 Work Items = 1, not 4), and
              it counts correctly even before an admin has ingested
              anything (grouped by the submission itself, not only by
              report_document_id). */}
          <MetricCard label="Reports Submitted" value={aggregateReportsByDocumentId(filteredTargets).length} icon={<FileText size={13} />} />
          <MetricCard
            label="Linked Work Items"
            value={aggregateReportsByDocumentId(filteredTargets).reduce((sum, r) => sum + r.linkedTargets.length, 0)}
            icon={<Link2 size={13} />}
          />
        </div>

        {externalJobError && (
          <div className="alert alert-error" style={{ marginBottom: 12 }}>
            {externalJobError}{" "}
            <button className="link-button" onClick={() => setExternalJobError(null)}>Dismiss</button>
          </div>
        )}

        {user?.role === "admin" && <DispatchExternalButton complaintId={complaint.id} />}

        <ExternalJobsSummary complaintId={complaint.id} />

        <h2 className="section-heading">Platform Breakdown</h2>
        <div className="metric-grid" style={{ marginBottom: 16 }}>
          {["website", "telegram", "android", "ios", "other"].map((platform) => (
            <MetricCard key={platform} label={platformMeta(platform).label} value={filteredTargets.filter((t) => t.platform === platform).length} />
          ))}
        </div>

        <div className="page-header-row">
          <h2 className="section-heading" style={{ margin: 0 }}>Work Items ({filteredTargets.length}{workItemFiltersActive ? ` of ${targets.length}` : ""})</h2>
        </div>
        <div className="filter-bar">
          <div className="filter-group">
            <span className="filter-label">Status</span>
            {[
              { value: "completed", label: "Completed" },
              { value: "pending", label: "Pending" },
              { value: "not_available", label: "Not Available" },
              { value: "duplicate", label: "Duplicate" },
            ].map((s) => (
              <label key={s.value} className="filter-chip">
                <input
                  type="checkbox"
                  checked={workItemStatusFilter.includes(s.value)}
                  onChange={() => setWorkItemStatusFilter((prev) =>
                    prev.includes(s.value) ? prev.filter((v) => v !== s.value) : [...prev, s.value],
                  )}
                />
                {s.label}
              </label>
            ))}
          </div>
          <div className="filter-group">
            <span className="filter-label">Platform</span>
            {["website", "telegram", "android", "ios", "other"].map((p) => (
              <label key={p} className="filter-chip">
                <input
                  type="checkbox"
                  checked={workItemPlatformFilter.includes(p)}
                  onChange={() => setWorkItemPlatformFilter((prev) =>
                    prev.includes(p) ? prev.filter((v) => v !== p) : [...prev, p],
                  )}
                />
                {platformMeta(p).label}
              </label>
            ))}
          </div>
          {workItemFiltersActive && (
            <button className="link-button" onClick={() => { setWorkItemStatusFilter([]); setWorkItemPlatformFilter([]); }}>
              Clear filters
            </button>
          )}
        </div>
        {user?.role === "admin" && (
          <div style={{ display: "flex", flexDirection: "column", gap: 8, marginBottom: 12 }}>
            <AddWorkItemForm complaintId={complaint.id} />
            <BulkImportPanel complaintId={complaint.id} />
            <BulkAssignBar complaintId={complaint.id} targetIds={selectedTargetIds} analysts={analysts ?? []} onDone={() => setSelectedTargetIds(new Set())} />
          </div>
        )}
        {filteredTargets.length === 0 ? (
          <EmptyState title="No Work Items match the current filters." action={
            workItemFiltersActive
              ? <button className="btn-secondary" onClick={() => { setWorkItemStatusFilter([]); setWorkItemPlatformFilter([]); }}>Clear filters</button>
              : undefined
          } />
        ) : (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              {canReassign && (
                <th>
                  <input
                    type="checkbox"
                    ref={(el) => {
                      if (el) el.indeterminate = selectedTargetIds.size > 0 && selectedTargetIds.size < filteredTargets.length;
                    }}
                    checked={filteredTargets.length > 0 && selectedTargetIds.size === filteredTargets.length}
                    onChange={() => {
                      setSelectedTargetIds((prev) =>
                        prev.size === filteredTargets.length ? new Set() : new Set(filteredTargets.map((t) => t.id)),
                      );
                    }}
                  />
                </th>
              )}
              <th>Platform</th><th>Target</th><th>Duplicate Of</th><th>Assigned</th><th>Status</th><th>Report</th><th>Integration</th><th>Details</th>
            </tr>
          </thead>
          <tbody>
            {filteredTargets.map((t) => (
              <tr key={t.id}>
                {canReassign && (
                  <td>
                    <input
                      type="checkbox" checked={selectedTargetIds.has(t.id)}
                      onChange={() => setSelectedTargetIds((prev) => {
                        const next = new Set(prev);
                        if (next.has(t.id)) next.delete(t.id); else next.add(t.id);
                        return next;
                      })}
                    />
                  </td>
                )}
                <td>
                  <span className="platform-tag">
                    {platformMeta(t.platform).icon}
                    {platformMeta(t.platform).label}
                  </span>
                </td>
                <td>
                  <TargetLink url={t.target_url} platform={t.platform} fallbackLabel={t.target_name} />
                  <div className="text-faint mono" style={{ fontSize: 10.5, marginTop: 2 }} title={t.id}>
                    WI-{t.id.slice(0, 8)}
                  </div>
                </td>
                <td>
                  {t.related_occurrences.length > 0 ? (
                    <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>
                      <button
                        className="link-button is-danger"
                        onClick={() => navigate(`/complaints/${t.related_occurrences[0].complaint_id}`)}
                      >
                        Complaint {t.related_occurrences[0].complaint_number}
                      </button>
                      {t.related_occurrences.length > 1 && (
                        <span className="text-faint" style={{ fontSize: 11 }}>
                          +{t.related_occurrences.length - 1} more — see Details
                        </span>
                      )}
                    </div>
                  ) : t.investigation_classification === "original" ? (
                    <span style={{ color: "var(--success)", fontWeight: 600, fontSize: 12 }}>Original</span>
                  ) : (
                    <span className="text-faint">—</span>
                  )}
                </td>
                <td>
                  {canReassign ? (
                    <AssignmentEditor complaintId={complaint.id} target={t} analysts={analysts ?? []} />
                  ) : (
                    t.assigned_to_name ?? "Unassigned"
                  )}
                  {t.assigned_to_name && t.assigned_at && (
                    <div className="text-faint" style={{ fontSize: 10.5, marginTop: 2 }}>
                      Since {new Date(t.assigned_at).toLocaleDateString()}
                    </div>
                  )}
                </td>
                <td><StatusBadge status={t.status} /></td>
                <td>
                  <ReportLinkEditor
                    complaintId={complaint.id} target={t}
                    canEdit={canEditPriority || t.assigned_to_user_id === user?.id}
                    siblingTargetsWithReports={targets.filter((st) => st.id !== t.id && st.report_document_id)}
                    eligibleLinkWorkItems={targets.filter((st) =>
                      st.id !== t.id && !st.has_report &&
                      (canEditPriority || st.assigned_to_user_id === user?.id),
                    )}
                  />
                </td>
                <td>
                  <WorkItemIntegrationCell jobs={externalJobs} targetId={t.id} onError={setExternalJobError} canRetry={user?.role === "admin"} />
                </td>
                <td>
                  <WorkItemDetailsCell
                    complaintId={complaint.id}
                    target={t}
                    canReassign={canReassign}
                    canEditPriority={canEditPriority}
                    canManageActions={canReassign || user?.role === "analyst"}
                    currentUserId={user?.id}
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
        )}
      </section>
    </div>
  );
}
