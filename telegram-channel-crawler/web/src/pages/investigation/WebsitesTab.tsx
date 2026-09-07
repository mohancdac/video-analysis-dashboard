/**
 * Every website this channel linked to, and whether it still answers.
 *
 * `blocked` is not `dead`: the site is up and refusing *our* request, which is evidence it is
 * alive. And a domain nobody has checked reports as unchecked, never as gone.
 */
import { useEffect, useState } from "react";
import type { ChannelWebsites, WebsiteRow } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Button, Card, CardHeader, Checkbox, DownloadLink, EmptyState, Field, Loading, Mono,
  PANEL_HEIGHT, Pill, Table, type Column,
} from "@/components";

const VERDICT: Record<string, { tone: "done" | "waiting" | "stalled" | "quiet"; label: string }> = {
  live: { tone: "done", label: "working" },
  blocked: { tone: "waiting", label: "blocked" },
  dead: { tone: "stalled", label: "not working" },
};

export function WebsitesTab({ channelId, onNotify }: {
  channelId: number;
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [data, setData] = useState<ChannelWebsites | null>(null);
  const [showHidden, setShowHidden] = useState(false);
  const [busy, setBusy] = useState(false);
  const [reason, setReason] = useState("");
  const [toSuppress, setToSuppress] = useState("");
  // The whole run's list, not this channel's. Suppression is run-wide, so reviewing it from
  // one channel's slice would only ever show the part that happens to appear here.
  const [allSuppressed, setAllSuppressed] = useState<string[] | null>(null);
  const [showSuppressed, setShowSuppressed] = useState(false);

  const load = () =>
    Promise.all([
      investigation.websites(channelId).then(setData).catch(() => setData(null)),
      investigation.suppressed().then((r) => setAllSuppressed(r.domains)).catch(
        () => setAllSuppressed(null)),
    ]);

  useEffect(() => {
    setData(null);
    load();
  }, [channelId]);

  if (!data) return <Loading label="Reading the website list" />;

  const shown = data.domains.filter((d) => showHidden || !d.hidden);
  const hiddenCount = data.domains.length - data.domains.filter((d) => !d.hidden).length;
  const unchecked = shown.filter((d) => !d.status.verdict).map((d) => d.value);
  const tally = { live: 0, blocked: 0, dead: 0 } as Record<string, number>;
  for (const d of shown) if (d.status.verdict) tally[d.status.verdict] = (tally[d.status.verdict] ?? 0) + 1;

  async function restore(domain: string) {
    setBusy(true);
    try {
      await investigation.unsuppress([domain]);
      onNotify("ok", `${domain} is back in the website lists, run-wide.`);
      await load();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  async function probe(targets: string[]) {
    if (targets.length === 0) return;
    setBusy(true);
    try {
      const result = await investigation.probe(targets);
      onNotify("ok",
        `Checked ${result.checked}: ${result.tally.live} working, ` +
        `${result.tally.blocked} blocked, ${result.tally.dead} not working.`);
      await load();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "The check did not run.");
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<WebsiteRow>[] = [
    {
      key: "value",
      header: "Website",
      render: (d) => (
        <div>
          <a href={`https://${d.value}`} target="_blank" rel="noreferrer"
             className="text-accent-link hover:text-ink-head">
            <Mono>{d.value}</Mono>
          </a>
          {d.shortener && (
            <div className="mt-0.5 text-sm text-risk-med-text">
              link shortener, so the real destination is hidden
            </div>
          )}
          {d.hidden && <div className="mt-0.5 text-sm text-ink-faint">hidden: {d.hidden}</div>}
        </div>
      ),
    },
    {
      key: "status",
      header: "Still up?",
      width: "150px",
      render: (d) => {
        const v = d.status.verdict ? VERDICT[d.status.verdict] : undefined;
        return v ? (
          <span title={d.status.detail ?? undefined}>
            <Pill tone={v.tone}>{v.label}</Pill>
          </span>
        ) : (
          <Pill tone="quiet">not checked</Pill>
        );
      },
    },
    { key: "mentions", header: "Mentions", align: "right", width: "100px",
      render: (d) => d.mentions.toLocaleString() },
    {
      key: "also", header: "Also in", align: "right", width: "100px",
      render: (d) => (
        <span className={d.also_channels > 1 ? "text-risk-med-text" : "text-ink-muted"}>
          {d.also_channels}
        </span>
      ),
    },
  ];

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <CardHeader
          title="Linked websites"
          action={
            <DownloadLink href={`/api/exports/iocs/domains.csv`}>Domains CSV</DownloadLink>
          }
        />
        <p className="pt-2 text-sm text-ink-faint">
          <span className="text-live-text">working</span>: the site answered.{" "}
          <span className="text-risk-med-text">blocked</span>: it is up but refused our
          request (bot protection); treat it as live.{" "}
          <span className="text-risk-high-text">not working</span>: no DNS record, nothing
          listening, or the page is gone. A checked site is checked for the whole team.
        </p>

        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button disabled={busy || unchecked.length === 0} onClick={() => probe(unchecked)}>
            {busy ? "Checking…" : `Check ${unchecked.length} new`}
          </Button>
          <Button disabled={busy || shown.length === 0}
                  onClick={() => probe(shown.map((d) => d.value))}>
            Re-check all {shown.length}
          </Button>
          <span className="text-sm text-ink-faint">
            {shown.length - unchecked.length} of {shown.length} checked ·{" "}
            {tally.live ?? 0} working · {tally.blocked ?? 0} blocked · {tally.dead ?? 0} not working
          </span>
        </div>

        {hiddenCount > 0 && (
          <Checkbox
            label={`Show the ${hiddenCount} hidden as mainstream or suppressed`}
            checked={showHidden}
            onChange={(e) => setShowHidden(e.target.checked)}
            hint="They are still stored and still count towards the risk score, they are just not evidence about this operator."
            className="mt-3"
          />
        )}

        <div className="mt-3">
          <Table
            columns={columns}
            rows={shown}
            rowKey={(d) => d.value}
            maxHeight={PANEL_HEIGHT}
            empty={
              <EmptyState
                kind={data.domains.length === 0 ? "crawl" : "query"}
                title="No websites on the list"
                detail={
                  data.domains.length === 0
                    ? "No websites were extracted from this channel's messages."
                    : `All ${data.domains.length} are mainstream platforms or suppressed. Tick the box above to see them.`
                }
              />
            }
          />
        </div>
      </Card>

      <Card className="p-4">
        <CardHeader title="Remove domains from this list" />
        <p className="pt-2 text-sm text-ink-faint">
          For sites that are not this operator's infrastructure but are not on the built-in
          platform list either. Applies run-wide, for everyone. The data stays in the database
          and keeps counting towards the risk score.
        </p>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <Field label="Domains, comma separated" value={toSuppress}
                 onChange={(e) => setToSuppress(e.target.value)}
                 placeholder="cdn.example, hosting.example" />
          <Field label="Why" value={reason} onChange={(e) => setReason(e.target.value)}
                 placeholder="hosting provider, not the operator" />
        </div>
        <Button
          className="mt-3"
          disabled={busy || !toSuppress.trim() || !reason.trim()}
          onClick={async () => {
            setBusy(true);
            try {
              await investigation.suppress(
                toSuppress.split(",").map((d) => d.trim()).filter(Boolean), reason.trim());
              onNotify("ok", "Removed from the website views, run-wide.");
              setToSuppress("");
              setReason("");
              await load();
            } catch (error) {
              onNotify("error", error instanceof Error ? error.message : "That did not work.");
            } finally {
              setBusy(false);
            }
          }}
        >
          Remove them
        </Button>
        {allSuppressed !== null && allSuppressed.length > 0 && (
          <div className="mt-4 border-t border-surface-line pt-3">
            <Button variant="link" className="px-0"
                    onClick={() => setShowSuppressed(!showSuppressed)}>
              {showSuppressed ? "Hide" : "Show"} the {allSuppressed.length} domain(s)
              suppressed run-wide
            </Button>
            {showSuppressed && (
              <div className="mt-2">
                <p className="mb-2 text-sm text-ink-faint">
                  Restoring one puts it back in every analyst's website list, in the IOC
                  exports and in the case file. Nothing about the score changes either way.
                </p>
                <Table
                  maxHeight={PANEL_HEIGHT}
                  columns={[
                    { key: "domain", header: "Domain",
                      render: (row: { domain: string }) => (
                        <Mono className="text-ink-body">{row.domain}</Mono>
                      ) },
                    { key: "action", header: "", align: "right" as const,
                      render: (row: { domain: string }) => (
                        <Button variant="link" disabled={busy}
                                onClick={() => void restore(row.domain)}>
                          Restore
                        </Button>
                      ) },
                  ]}
                  rows={allSuppressed.map((domain) => ({ domain }))}
                  rowKey={(row) => row.domain}
                  empty={<EmptyState kind="crawl" title="Nothing is suppressed"
                                     detail="Every domain the crawl found is in the lists." />}
                />
              </div>
            )}
          </div>
        )}
      </Card>

      <Card className="p-4">
        <CardHeader title={`Full URLs as posted (${data.urls.length})`} />
        <p className="pt-2 text-sm text-ink-faint">
          The exact links, including paths and affiliate codes: a referral code repeated
          across channels ties them to one promoter.
        </p>
        <div className="mt-3">
          <Table
            columns={[
              { key: "value", header: "URL",
                render: (u: { value: string }) => <Mono className="text-ink-body">{u.value}</Mono> },
              { key: "mentions", header: "Mentions", align: "right", width: "100px",
                render: (u: { mentions: number }) => u.mentions },
            ]}
            rows={data.urls}
            rowKey={(u) => u.value}
            maxHeight={PANEL_HEIGHT}
            empty={<EmptyState kind="crawl" title="No URLs recorded"
                               detail="No full links were extracted from this channel." />}
          />
        </div>
      </Card>
    </div>
  );
}
