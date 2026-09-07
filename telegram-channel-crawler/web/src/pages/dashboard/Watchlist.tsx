/**
 * Channels advertised as somebody's backup or successor.
 *
 * They score low or Unassessed by design — most are still empty — so they never appear in the
 * risk bands. The ones with nothing stored are the point of the list: they go live the moment
 * a ban lands, and there is nothing collected to assess them by.
 *
 * Rendered as a tab beside the risk bands rather than as a panel of its own, because it
 * answers the same question those tabs do — "which channels" — and a reader scanning the
 * bands for a name would otherwise never find one that is only ever listed here.
 *
 * The fetch lives in `RiskBands`, which needs the count for the tab label. This component
 * renders what it is handed.
 */
import type { WatchlistRow } from "@/lib/api";
import {
  Banner, EmptyState, Loading, Mono, PANEL_HEIGHT, Table, type Column,
} from "@/components";

export function Watchlist({ rows, empty, loading }: {
  rows: WatchlistRow[];
  empty: number;
  loading: boolean;
}) {

  const columns: Column<WatchlistRow>[] = [
    { key: "id", header: "Backup channel",
      render: (r) => <Mono className="text-ink-body">@{r.identifier}</Mono> },
    {
      key: "risk", header: "Promoter risk", align: "right", width: "130px",
      render: (r) => (
        <span className={r.promoter_risk >= 60 ? "text-risk-high-text" : "text-ink-muted"}>
          {r.promoter_risk}/100
        </span>
      ),
    },
    { key: "by", header: "Promoted by", render: (r) => r.promoted_by ?? "—" },
    { key: "phrase", header: "Phrase", render: (r) => r.phrase ?? "—" },
    {
      key: "stored", header: "Stored", align: "right", width: "120px",
      render: (r) =>
        r.target_messages > 0 ? (
          <span className="text-ink-muted">{r.target_messages.toLocaleString()}</span>
        ) : (
          <span className="text-risk-med-text">nothing</span>
        ),
    },
  ];

  return (
    <>
      <p className="text-sm text-ink-faint">
        Channels named as somebody's backup or successor: where the audience goes when the
        main channel is banned. Ranked by how dangerous the channel advertising them is, not by
        their own score: most have no score, which is exactly why they are here.
      </p>
      {empty > 0 && (
        <Banner tone="warning">
          {empty} of {rows.length} have no stored messages, empty or never crawled. Those are
          the ones that go live the moment a ban lands.
        </Banner>
      )}
      <div className="mt-3">
        {loading ? (
          <Loading label="Reading the watchlist" />
        ) : (
          <Table
            columns={columns}
            rows={rows}
            rowKey={(r) => r.identifier}
            maxHeight={PANEL_HEIGHT}
            empty={
              <EmptyState
                kind="crawl"
                title="No backup claims found yet"
                detail="Nothing in the stored messages advertises a successor channel. Run scripts/detect_backups.py, which reads what is already collected and costs no Telegram API calls."
              />
            }
          />
        )}
      </div>
    </>
  );
}
