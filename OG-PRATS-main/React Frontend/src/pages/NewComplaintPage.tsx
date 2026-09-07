import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { FilePlus2, AlertTriangle } from "lucide-react";
import { apiPost } from "../api/client";
import { PageHeader } from "../components/ui/MetricCard";
import type { ComplaintDetail } from "../types/workItem";

export default function NewComplaintPage() {
  const navigate = useNavigate();
  const [complaintNumber, setComplaintNumber] = useState("");
  const [subject, setSubject] = useState("");
  const [receivedDate, setReceivedDate] = useState("");
  const [priority, setPriority] = useState("medium");
  const [referenceLink, setReferenceLink] = useState("");
  const [remarks, setRemarks] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const result = await apiPost<ComplaintDetail>("/complaints", {
        complaint_number: complaintNumber.trim(),
        subject: subject.trim() || null,
        received_date: receivedDate || null,
        priority,
        reference_link: referenceLink.trim() || null,
        remarks: remarks.trim() || null,
      });
      navigate(`/complaints/${result.complaint.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create complaint.");
      setSubmitting(false);
    }
  }

  return (
    <div className="page">
      <PageHeader icon={<FilePlus2 size={22} />} title="New Complaint" subtitle="Only a complaint number is required." />

      {error && (
        <div className="alert alert-error">
          <AlertTriangle size={14} />
          <span className="alert-body">{error}</span>
        </div>
      )}

      <form onSubmit={handleSubmit} className="login-card" style={{ margin: 0, width: 440, borderTop: "4px solid var(--navy)" }}>
        <label>
          Complaint Number *
          <input type="text" value={complaintNumber} onChange={(e) => setComplaintNumber(e.target.value)} required autoFocus />
        </label>
        <label>
          Subject
          <input type="text" value={subject} onChange={(e) => setSubject(e.target.value)} />
        </label>
        <label>
          Received Date
          <input type="date" value={receivedDate} onChange={(e) => setReceivedDate(e.target.value)} />
        </label>
        <label>
          Priority
          <select value={priority} onChange={(e) => setPriority(e.target.value)}>
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </label>
        <label>
          Reference Link
          <input type="text" value={referenceLink} onChange={(e) => setReferenceLink(e.target.value)} />
        </label>
        <label>
          Remarks
          <textarea value={remarks} onChange={(e) => setRemarks(e.target.value)} rows={3} />
        </label>
        <button type="submit" disabled={submitting || !complaintNumber.trim()}>
          {submitting ? "Creating…" : "Create Complaint"}
        </button>
      </form>
    </div>
  );
}
