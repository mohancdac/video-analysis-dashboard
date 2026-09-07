import { Table, type Column } from "./Table";
import { RiskBadge } from "./RiskBadge";
import { LivenessPill } from "./LivenessPill";
import { Mono } from "./Mono";
import type { ReactNode } from "react";

/**
 * A list of channels, rendered the same way everywhere one appears.
 *
 * **Provenance travels.** The risk cell is a `RiskBadge`, so a verdict an analyst set can
 * never be presented as the model's own; the liveness cell is a `LivenessPill`, so unchecked
 * reads as absence of information rather than as a clean bill of health. A screen that built
 * its own cells would drop one of those the first time the column list changed.
 */
export interface ChannelRow {
  channel_id: number;
  title: string | null;
  username: string | null;
  tme_link: string | null;
  risk_score: number | null;
  classifier_result: string | null;
  risk_source?: string | null;
  risk_set_by?: string | null;
  classifier_score?: number | null;
  classifier_classification?: string | null;
  member_count: number | null;
  targets_india?: boolean;
  language?: string | null;
  status?: string | null;
  status_state?: string | null;
  status_checked_at?: string | null;
  status_checked_by?: string | null;
  evidence_count?: number | null;
}

export function ChannelTable({ rows, empty, extra = [], onOpen, maxHeight }: {
  rows: ChannelRow[];
  empty: ReactNode;
  /** Columns a screen appends. Always AFTER these — analysts diff and concatenate exports. */
  extra?: Column<ChannelRow>[];
  onOpen?: (row: ChannelRow) => void;
  /** Scroll inside itself past this height. See `Table`. */
  maxHeight?: number;
}) {
  const columns: Column<ChannelRow>[] = [
    {
      key: "risk",
      header: "Risk",
      width: "190px",
      render: (row) => (
        <RiskBadge
          risk={{
            score: row.risk_score,
            classification: row.classifier_result,
            source: row.risk_source,
            set_by: row.risk_set_by,
            classifier_score: row.classifier_score,
            classifier_classification: row.classifier_classification,
          }}
        />
      ),
    },
    {
      key: "channel",
      header: "Channel",
      render: (row) => (
        <div>
          <div className="flex items-center gap-1.5">
            {onOpen ? (
              <button
                onClick={() => onOpen(row)}
                className="text-left text-accent-link hover:text-ink-head focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
              >
                {row.title || "Untitled"}
              </button>
            ) : (
              <span className="text-ink-body">{row.title || "Untitled"}</span>
            )}
            {/* Not a flag emoji: this marks content aimed at an Indian audience, which is the
                niche the whole crawl exists to map, and it needs a word rather than a picture. */}
            {row.targets_india && (
              <span className="rounded-sm border border-surface-line px-1 text-xs text-ink-muted">
                India
              </span>
            )}
          </div>
          <div className="text-sm text-ink-faint">
            {row.username ? <Mono>@{row.username}</Mono> : <span>private</span>}
            {/* Each link says what it opens. This one was "open" while it was the only one;
                beside a second link that word names neither destination. */}
            {row.tme_link && (
              <>
                {" · "}
                <a href={row.tme_link} target="_blank" rel="noreferrer"
                   className="text-accent-link hover:text-ink-head">Telegram</a>
              </>
            )}
            {/* A real href rather than a router push, because the point is the new tab: the
                title beside it already opens the case file in place, and an analyst working
                down a band wants the row they are reading kept where it is. A plain link is
                also what makes the browser's own "open in new tab" and copy-link work. */}
            {" · "}
            <a href={`/investigation?channel=${row.channel_id}`}
               target="_blank" rel="noreferrer"
               className="text-accent-link hover:text-ink-head">case file</a>
          </div>
        </div>
      ),
    },
    {
      key: "liveness",
      header: "Still up?",
      width: "140px",
      render: (row) => (
        <LivenessPill
          status={{
            state: row.status_state ?? null,
            checked_at: row.status_checked_at,
            checked_by: row.status_checked_by,
          }}
        />
      ),
    },
    {
      key: "members",
      header: "Members",
      align: "right",
      width: "100px",
      render: (row) => (row.member_count ?? 0).toLocaleString(),
    },
    ...extra,
  ];

  return (
    <Table columns={columns} rows={rows} rowKey={(r) => r.channel_id} empty={empty}
           maxHeight={maxHeight} />
  );
}
