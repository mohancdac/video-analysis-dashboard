/**
 * Channels grouped by band, one tab each, plus the backup watchlist.
 *
 * The bands come from the server (`risk.bucket`), never from a score comparison written here:
 * two of them — Unassessed and Already banned — are statements about whether the channel could
 * be *read*, which no threshold on a number can express.
 *
 * The watchlist sits here rather than in a panel of its own because it answers the same
 * question the tabs do — "which channels" — and the rows on it appear in no band: they score
 * low or Unassessed by design, most being empty. A reader scanning for a name would never find
 * one listed only somewhere else on the page.
 */
import { useEffect, useState } from "react";
import type { Bands, ChannelPage, SearchChannel, WatchlistRow } from "@/lib/api";
import { dashboard } from "@/lib/api";
import {
  Banner, Card, ChannelTable, Checkbox, DownloadLink, EmptyState, Loading, Pager,
  PANEL_HEIGHT, Tabs, type ChannelRow, type Tab,
} from "@/components";
import { Watchlist } from "./Watchlist";

const TABS: Tab[] = [
  { key: "high", label: "High risk", tone: "high" },
  { key: "medium", label: "Medium risk", tone: "medium" },
  { key: "low", label: "Low risk", tone: "low" },
  { key: "unassessed", label: "Unassessed", tone: "none" },
  { key: "banned", label: "Already banned", tone: "high" },
  { key: "backup", label: "Backup watchlist", tone: "none" },
];

/** Rows per page. The server caps a page at 500; 200 is a screen somebody can scan. */
const PAGE = 200;

/** The tab labels again, keyed, so the download button names the band it will hand over. */
const LABEL: Record<string, string> = Object.fromEntries(
  TABS.map((t) => [t.key, t.label]),
);

const NOTE: Record<string, string> = {
  unassessed:
    "Scored low because we could not read them, not because they are clean: image-only " +
    "channels whose captions are absent, and channels Telegram geo-restricts for this " +
    "account. Treat as pending review.",
  banned:
    "Telegram has already restricted these. The score is deliberately not raised.a ban is " +
    "an outcome, not a risk level, and inventing a number for a channel that is gone would " +
    "put it on the classifier's scale. Below the medium cutoff they appear only here.",
};

export function RiskBands({ bands, onOpen }: {
  bands: Bands;
  onOpen: (channelId: number) => void;
}) {
  const [active, setActive] = useState("high");
  const [indiaOnly, setIndiaOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<ChannelPage | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);
  const [watch, setWatch] = useState<{ rows: WatchlistRow[]; empty: number } | null>(null);

  // Fetched once, here rather than in the tab, because the count is needed for the tab label
  // before anybody opens it. Failure is silent: the risk bands are the reason this panel
  // exists and must still render when the watchlist cannot be read.
  useEffect(() => {
    dashboard.watchlist()
      .then((r) => setWatch({ rows: r.watchlist, empty: r.empty }))
      .catch(() => setWatch({ rows: [], empty: 0 }));
  }, []);

  // Changing the band or the filter goes back to the first page. Page 8 of High risk is not
  // page 8 of Medium, and landing on an offset past the end of a smaller band shows an empty
  // table that reads as a band with nothing in it.
  useEffect(() => {
    setOffset(0);
  }, [active, indiaOnly]);

  useEffect(() => {
    if (active === "backup") return;
    setLoading(true);
    // The band is named, never derived. The server buckets it with the same rule that
    // produced the counts on these tabs, so a row cannot land under a label it contradicts.
    dashboard
      .band(active, { targetsIndia: indiaOnly, limit: PAGE, offset })
      .then((result) => {
        setPage(result);
        setFailed(null);
      })
      .catch((error) => setFailed(error instanceof Error ? error.message : "Could not load."))
      .finally(() => setLoading(false));
  }, [active, indiaOnly, offset]);

  // The download follows the tab and the checkbox, so the file holds the rows on screen
  // rather than the whole roster. `band` resolves server-side through the same rule that
  // filled this table, which is what stops a CSV labelled "High risk" from being a score
  // filter that disagrees with it.
  const csvHref =
    active === "backup"
      ? "/api/exports/channels.csv"
      : `/api/exports/channels.csv?band=${active}${indiaOnly ? "&targets_india=true" : ""}`;
  const csvTitle =
    active === "backup"
      ? "Every channel, in the 14 shared columns"
      : `Every channel in ${LABEL[active]}${indiaOnly ? ", India-targeting only" : ""}, `
        + "in the 14 shared columns. Not only the page on screen.";

  const counts: Record<string, number> = {
    high: bands.high, medium: bands.medium, low: bands.low,
    unassessed: bands.unassessed, banned: bands.banned,
    backup: watch?.rows.length ?? 0,
  };

  return (
    <Card className="p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-ink-head">Channels</h2>
          <p className="mt-0.5 text-sm text-ink-faint">
            Set by names the analyst where a verdict was overruled by hand; blank is the
            classifier's own. Banned overlaps the bands above the cutoff, so these do not sum
            to the total.
          </p>
        </div>
        <DownloadLink href={csvHref} title={csvTitle}>
          {active === "backup" ? "Channels CSV" : `${LABEL[active]} CSV`}
        </DownloadLink>
      </div>

      {active !== "backup" && (
      <Checkbox
        label="India-targeting channels only"
        checked={indiaOnly}
        onChange={(e) => setIndiaOnly(e.target.checked)}
        hint="Script, UPI or INR, Indian bookmakers, or Hinglish"
        className="mb-3"
      />
      )}

      <Tabs
        tabs={TABS.map((t) => ({ ...t, count: counts[t.key] }))}
        active={active}
        onSelect={setActive}
      >
        {NOTE[active] && <Banner tone="warning">{NOTE[active]}</Banner>}
        {failed && active !== "backup" && <Banner tone="error">{failed}</Banner>}
        {active === "backup" ? (
          <div className="mt-3">
            <Watchlist rows={watch?.rows ?? []} empty={watch?.empty ?? 0}
                       loading={watch === null} />
          </div>
        ) : loading ? (
          <Loading label="Reading the roster" />
        ) : (
          <div className="mt-3">
            <ChannelTable
              rows={(page?.items ?? []) as ChannelRow[]}
              onOpen={(row) => onOpen(row.channel_id)}
              maxHeight={PANEL_HEIGHT}
              empty={
                <EmptyState
                  kind="query"
                  title="Nothing in this band"
                  detail={`No channel matched, out of ${bands.high + bands.medium + bands.low + bands.unassessed} assessed.`}
                />
              }
            />
            {page && (
              <Pager
                offset={page.offset}
                limit={page.limit}
                total={page.total}
                busy={loading}
                onChange={setOffset}
              />
            )}
          </div>
        )}
      </Tabs>
    </Card>
  );
}

export type { SearchChannel };
