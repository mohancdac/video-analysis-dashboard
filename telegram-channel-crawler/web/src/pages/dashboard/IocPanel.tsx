/**
 * Every indicator extracted from crawled messages.
 *
 * Mentions is how often it was seen; Channels is how many distinct channels carried it — and
 * the second is the one that links operators. A value in eleven channels is infrastructure.
 */
import { useEffect, useState } from "react";
import type { IocRow } from "@/lib/api";
import { dashboard } from "@/lib/api";
import {
  Banner, Card, CardHeader, CopyButton, DownloadLink, EmptyState, Field, HALF_PANEL_HEIGHT,
  Loading, Mono, Table, Tabs, type Column, type Tab,
} from "@/components";

const KINDS: Tab[] = [
  { key: "domains", label: "Domains" },
  { key: "urls", label: "URLs" },
  { key: "emails", label: "Emails" },
  { key: "phones", label: "Phones" },
  { key: "upis", label: "UPI IDs" },
  { key: "wallets", label: "Wallets" },
  { key: "bots", label: "Bots" },
  { key: "admins", label: "Admins" },
];

export function IocPanel() {
  const [kind, setKind] = useState("domains");
  const [q, setQ] = useState("");
  const [rows, setRows] = useState<IocRow[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    setLoading(true);
    const timer = window.setTimeout(() => {
      dashboard
        .iocs(kind, { q: q.trim() || undefined, limit: 200 })
        .then((result) => { setRows(result.items); setTotal(result.total); setFailed(null); })
        .catch((e) => setFailed(e instanceof Error ? e.message : "Could not read indicators."))
        .finally(() => setLoading(false));
    }, 250);
    return () => window.clearTimeout(timer);
  }, [kind, q]);

  const columns: Column<IocRow>[] = [
    {
      key: "value",
      header: "Value",
      render: (row) => (
        <span className="flex items-center gap-2">
          <Mono className="text-ink-body">{row.value}</Mono>
          <CopyButton text={row.value} />
        </span>
      ),
    },
    { key: "mentions", header: "Mentions", align: "right", width: "110px",
      render: (row) => row.mentions.toLocaleString() },
    {
      key: "channels",
      header: "Channels",
      align: "right",
      width: "110px",
      render: (row) => (
        <span className={row.channels > 1 ? "text-risk-med-text" : "text-ink-muted"}>
          {row.channels.toLocaleString()}
        </span>
      ),
    },
  ];

  return (
    <Card className="p-4">
      <CardHeader
        title="Extracted indicators"
        action={
          <DownloadLink href={`/api/exports/iocs/${kind}.csv`}>
            {kind} CSV
          </DownloadLink>
        }
      />
      <p className="px-0 pt-3 text-sm text-ink-faint">
        Straight from the crawled messages. A value appearing in more than one channel is the
        cheapest same-operator evidence this dataset holds, so that column is the one to read.
      </p>

      <div className="mt-3">
        <Tabs tabs={KINDS} active={kind} onSelect={setKind}>
          <Field
            label="Filter indicators"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="substring match"
            className="mb-3"
          />
          {failed && <Banner tone="error">{failed}</Banner>}
          {loading ? (
            <Loading label="Reading indicators" />
          ) : (
            <>
              <Table
                columns={columns}
                rows={rows}
                rowKey={(r) => r.value}
                maxHeight={HALF_PANEL_HEIGHT}
                empty={
                  <EmptyState
                    kind={total === 0 && !q ? "crawl" : "query"}
                    title="Nothing here"
                    detail={
                      total === 0 && !q
                        ? `No ${kind} have been collected at all, so this says nothing about any particular value.`
                        : `No ${kind} matched, out of ${total.toLocaleString()} collected.`
                    }
                  />
                }
              />
              {rows.length > 0 && (
                <p className="mt-2 flex items-center gap-3 text-sm text-ink-faint">
                  <span>
                    Showing {rows.length.toLocaleString()} of {total.toLocaleString()}.
                  </span>
                  <CopyButton
                    text={rows.map((r) => r.value).join("\n")}
                    label="Copy these values"
                  />
                </p>
              )}
            </>
          )}
        </Tabs>
      </div>
    </Card>
  );
}
