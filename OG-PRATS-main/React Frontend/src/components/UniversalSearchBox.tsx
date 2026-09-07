import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Search, X, FileText, User as UserIcon, Loader2, ArrowRight, ClipboardList } from "lucide-react";
import { apiGet } from "../api/client";
import { PriorityBadge, StatusBadge } from "./ui/Badges";
import { resolveTelegramLink } from "../utils/links";
import type { UniversalSearchResponse } from "../types/search";

// The dropdown is a PREVIEW, not the full result set -- showing all up to
// 10-per-category (40 rows) made the dropdown tall enough to cover most
// of the page underneath it, which is what was actually wrong visually.
// "View all results" is what the full page (with all up to 10 per
// category, plus filters) is for.
const PREVIEW_COUNT = 3;

export default function UniversalSearchBox() {
  const [inputValue, setInputValue] = useState("");
  const [debounced, setDebounced] = useState("");
  const [open, setOpen] = useState(false);
  const [selectedIndex, setSelectedIndex] = useState(-1);
  const navigate = useNavigate();
  const containerRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(inputValue.trim()), 300);
    return () => clearTimeout(timer);
  }, [inputValue]);

  const { data, isFetching } = useQuery({
    queryKey: ["universal-search", debounced],
    queryFn: () => apiGet<UniversalSearchResponse>("/search", { q: debounced }),
    enabled: debounced.length >= 2,
  });

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key === "k") {
        const active = document.activeElement;
        const alreadyTyping = active instanceof HTMLInputElement || active instanceof HTMLTextAreaElement;
        if (!alreadyTyping || active === inputRef.current) {
          e.preventDefault();
          inputRef.current?.focus();
        }
      }
      if (e.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  function goToComplaint(id: string) {
    setOpen(false);
    navigate(`/complaints/${id}`);
  }

  function clearInput() {
    setInputValue("");
    setDebounced("");
    inputRef.current?.focus();
  }

  // Sliced ONCE here and reused for both the flat keyboard-navigation list
  // and the actual rendered rows below, so arrow keys can never "select"
  // a row that isn't visible in the preview.
  const previewComplaints = data?.complaints.slice(0, PREVIEW_COUNT) ?? [];
  const previewWorkItems = data?.work_items.slice(0, PREVIEW_COUNT) ?? [];
  const previewReports = data?.reports.slice(0, PREVIEW_COUNT) ?? [];
  const previewUsers = data?.users.slice(0, PREVIEW_COUNT) ?? [];

  const hasResults = data && data.total > 0;
  const hasMoreThanPreview = data && (
    data.complaints.length > PREVIEW_COUNT || data.work_items.length > PREVIEW_COUNT
    || data.reports.length > PREVIEW_COUNT || data.users.length > PREVIEW_COUNT
  );

  const flatResults: { action: () => void }[] = [
    ...previewComplaints.map((c) => ({ action: () => goToComplaint(c.id) })),
    ...previewWorkItems.map((w) => ({ action: () => goToComplaint(w.complaint_id) })),
    ...previewReports.map(() => ({ action: () => { setOpen(false); navigate("/report-intelligence"); } })),
    ...previewUsers.map(() => ({ action: () => { setOpen(false); navigate("/users"); } })),
  ];

  useEffect(() => { setSelectedIndex(-1); }, [data]);

  return (
    <div ref={containerRef} className="command-search">
      <div className="command-search-input-wrap">
        <Search size={15} />
        <input
          ref={inputRef}
          type="text"
          placeholder="Search complaints, links, reports, analysts…"
          value={inputValue}
          onChange={(e) => { setInputValue(e.target.value); setOpen(true); }}
          onFocus={() => inputValue.trim().length >= 2 && setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown" && open && flatResults.length > 0) {
              e.preventDefault();
              setSelectedIndex((i) => Math.min(i + 1, flatResults.length - 1));
            } else if (e.key === "ArrowUp" && open && flatResults.length > 0) {
              e.preventDefault();
              setSelectedIndex((i) => Math.max(i - 1, 0));
            } else if (e.key === "Enter") {
              if (selectedIndex >= 0 && flatResults[selectedIndex]) {
                flatResults[selectedIndex].action();
              } else if (inputValue.trim().length >= 2) {
                setOpen(false);
                navigate(`/search?q=${encodeURIComponent(inputValue.trim())}`);
              }
            }
          }}
        />
        {isFetching && debounced.length >= 2 ? (
          <Loader2 size={13} style={{ animation: "spin 0.7s linear infinite", color: "var(--text-faint)" }} />
        ) : inputValue ? (
          <button className="command-search-clear" onClick={clearInput} aria-label="Clear search"><X size={11} /></button>
        ) : (
          <span className="command-search-kbd">⌘K</span>
        )}
      </div>

      {open && debounced.length >= 2 && (
        <div className="command-search-panel">
          {!hasResults && !isFetching && (
            <div className="command-search-empty">
              <div className="text-muted">No results found for "{debounced}".</div>
              <div className="text-faint" style={{ marginTop: 6, fontSize: 12 }}>
                Try searching by: complaint number, URL, Telegram channel, analyst, status, or priority.
              </div>
            </div>
          )}

          {previewComplaints.length > 0 && (
            <div className="command-search-group">
              <div className="command-search-group-title">
                Complaints{data && data.complaints.length > PREVIEW_COUNT ? ` (${data.complaints.length})` : ""}
              </div>
              {previewComplaints.map((c, i) => (
                <div
                  key={c.id} className={`command-search-row${selectedIndex === i ? " is-active" : ""}`}
                  onClick={() => goToComplaint(c.id)}
                >
                  <ClipboardList size={14} />
                  <span>
                    <span className="mono">{c.complaint_number}</span>{" "}
                    <PriorityBadge priority={c.priority} /> <StatusBadge status={c.status} />
                  </span>
                </div>
              ))}
            </div>
          )}

          {previewWorkItems.length > 0 && (
            <div className="command-search-group">
              <div className="command-search-group-title">
                Work Items{data && data.work_items.length > PREVIEW_COUNT ? ` (${data.work_items.length})` : ""}
              </div>
              {previewWorkItems.map((w, i) => (
                <div
                  key={w.id} className={`command-search-row${selectedIndex === previewComplaints.length + i ? " is-active" : ""}`}
                  onClick={() => goToComplaint(w.complaint_id)}
                >
                  <ArrowRight size={14} />
                  <span style={{ minWidth: 0 }}>
                    <div className="mono" style={{ fontSize: 12 }}>
                      {w.platform === "telegram"
                        ? resolveTelegramLink(w.target_url)?.label ?? resolveTelegramLink(w.target_name)?.label ?? w.target_name
                        : w.target_url ?? w.target_name}
                    </div>
                    <div className="text-muted" style={{ fontSize: 11 }}>
                      Complaint {w.complaint_number} · {w.platform} ·{" "}
                      {w.investigation_classification === "duplicate" ? "Duplicate" : w.status.replace("_", " ")}
                    </div>
                  </span>
                </div>
              ))}
            </div>
          )}

          {previewReports.length > 0 && (
            <div className="command-search-group">
              <div className="command-search-group-title">
                Reports{data && data.reports.length > PREVIEW_COUNT ? ` (${data.reports.length})` : ""}
              </div>
              {previewReports.map((r, i) => (
                <div
                  key={r.id} className={`command-search-row${selectedIndex === previewComplaints.length + previewWorkItems.length + i ? " is-active" : ""}`}
                  onClick={() => { setOpen(false); navigate(`/report-intelligence`); }}
                >
                  <FileText size={14} />
                  <span style={{ minWidth: 0 }}>
                    <div style={{ fontSize: 12 }}>{r.report_name} {r.complaint_number ? `— Complaint ${r.complaint_number}` : ""}</div>
                    <div className="text-muted" style={{ fontSize: 11 }}>{r.matched_snippet.slice(0, 80)}…</div>
                  </span>
                </div>
              ))}
            </div>
          )}

          {previewUsers.length > 0 && (
            <div className="command-search-group">
              <div className="command-search-group-title">
                Analysts / Users{data && data.users.length > PREVIEW_COUNT ? ` (${data.users.length})` : ""}
              </div>
              {previewUsers.map((u, i) => (
                <div
                  key={u.id} className={`command-search-row${selectedIndex === previewComplaints.length + previewWorkItems.length + previewReports.length + i ? " is-active" : ""}`}
                  onClick={() => { setOpen(false); navigate(`/users`); }}
                >
                  <UserIcon size={14} />
                  <span>{u.full_name} <span className="text-muted">@{u.username}</span></span>
                </div>
              ))}
            </div>
          )}

          {hasResults && (
            <div className="command-search-viewall" onClick={() => { setOpen(false); navigate(`/search?q=${encodeURIComponent(debounced)}`); }}>
              {hasMoreThanPreview ? "View all results" : "View full results page"} <ArrowRight size={13} />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
