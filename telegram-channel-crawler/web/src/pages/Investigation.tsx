/**
 * The full case file for one channel.
 *
 * Five tabs around one verdict, and a collapsed panel for reading more of the channel from
 * Telegram. That panel was once a form at the top of this page and was removed, because the
 * first thing on a case file was a dozen controls rather than the channel somebody came to
 * read. It is back collapsed rather than not at all: an analyst who has just read the
 * messages and found the history thin should not have to copy the handle to another screen.
 * It renders `LaunchForm` itself, so the fetch window has one definition and the Fetch screen
 * remains where a job is followed.
 */
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { ChannelDetail, ReportFormat, SearchChannel } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Banner, Card, DownloadLink, EmptyState, EntityRow, ErrorBoundary, Field, Loading, Mono,
  PageHeader, RiskBadge, ScrollArea, Tabs, ToastStack, type Tab,
} from "@/components";
import { useToasts } from "@/lib/useToasts";
import { AttachmentsTab } from "./investigation/AttachmentsTab";
import { MessagesTab } from "./investigation/MessagesTab";
import { NetworkTab } from "./investigation/NetworkTab";
import { CaseOverviewStrip } from "./investigation/CaseOverviewStrip";
import { FetchMore } from "./investigation/FetchMore";
import { VerdictHeader } from "./investigation/VerdictHeader";
import { WebsitesTab } from "./investigation/WebsitesTab";
import { WhyFlagged } from "./investigation/WhyFlagged";

const TABS: Tab[] = [
  { key: "why", label: "Why it was flagged" },
  { key: "network", label: "Network" },
  { key: "websites", label: "Websites" },
  { key: "files", label: "Attachments" },
  { key: "messages", label: "Messages" },
];

export function Investigation() {
  const [params, setParams] = useSearchParams();
  const { messages, push, dismiss } = useToasts();
  const [channel, setChannel] = useState<ChannelDetail | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [tab, setTab] = useState("why");

  // The channel lives in the URL, so a case file can be bookmarked, reloaded and pasted to a
  // colleague. Every hand-off into this screen — Dashboard, Fetch, a reference in the network
  // tab — is the same link.
  const channelId = params.get("channel");

  const load = useCallback(() => {
    if (!channelId) return;
    setChannel(null);
    investigation
      .channel(Number(channelId))
      .then((c) => { setChannel(c); setFailed(null); })
      .catch((e) => setFailed(e instanceof Error ? e.message : "Could not read that channel."));
  }, [channelId]);

  useEffect(load, [load]);

  const open = (id: number) => setParams({ channel: String(id) });

  return (
    <>
      <PageHeader
        title="Investigation"
        subtitle="The full case file for one channel: why it scored what it did, who it is connected to, what it links to, what it attached, and what it said."
        action={channel && <CaseExports channel={channel} />}
      />

      <ChannelPicker current={channel} onOpen={open} />

      {!channelId ? null : failed ? (
        <Banner tone="error">{failed}</Banner>
      ) : !channel ? (
        <Loading label="Reading the case file" />
      ) : (
        <div className="mt-5 space-y-5">
          <VerdictHeader channel={channel} onChanged={load} onNotify={push} />
          <CaseOverviewStrip channelId={channel.channel_id} />
          {/* Below the verdict and the overview, and collapsed. The reason the launch
              controls came off this page was that they pushed the case file below a dozen
              inputs; the action belongs here, the form does not open by default. */}
          <ErrorBoundary what="The fetch panel">
            <FetchMore channel={channel} onNotify={push} />
          </ErrorBoundary>

          <Tabs tabs={TABS} active={tab} onSelect={setTab}>
            <ErrorBoundary what={`The ${tab} tab`}>
              {tab === "why" && <WhyFlagged channel={channel} />}
              {tab === "network" && (
                <NetworkTab channelId={channel.channel_id} onOpen={open} />
              )}
              {tab === "websites" && (
                <WebsitesTab channelId={channel.channel_id} onNotify={push} />
              )}
              {tab === "files" && (
                <AttachmentsTab channelId={channel.channel_id} username={channel.username} />
              )}
              {tab === "messages" && <MessagesTab channel={channel} />}
            </ErrorBoundary>
          </Tabs>
        </div>
      )}

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}

/** Find a channel by handle, title or id. */
function ChannelPicker({ current, onOpen }: {
  current: ChannelDetail | null;
  onOpen: (id: number) => void;
}) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchChannel[] | null>(null);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) {
      setHits(null);
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      investigation
        .find(term)
        .then((r) => live && setHits(r.channels))
        .catch(() => live && setHits([]));
    }, 300);
    return () => { live = false; window.clearTimeout(timer); };
  }, [q]);

  return (
    <Card className="p-4">
      <Field
        label="Which channel"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="@handle, a title, or a numeric channel id"
        hint={current ? `Showing ${current.title || current.channel_id}.` : undefined}
      />
      {hits !== null && (
        <ScrollArea height={240} className="mt-3 space-y-1.5 pr-1">
          {hits.length === 0 ? (
            <EmptyState kind="query" title="No channel matches"
                        detail="Nothing in this dataset has that handle, title or id. The Fetch screen can read a channel nobody has crawled." />
          ) : (
            hits.map((c) => (
              <EntityRow
                key={c.channel_id}
                label={
                  <>
                    {c.title || "Untitled"}
                    {c.username && <Mono className="ml-2 text-ink-faint">@{c.username}</Mono>}
                  </>
                }
                trailing={
                  <RiskBadge
                    risk={{ score: c.risk_score, classification: c.classifier_result,
                            source: c.risk_source, set_by: c.risk_set_by }}
                    compact
                  />
                }
                onOpen={() => { onOpen(c.channel_id); setQ(""); setHits(null); }}
              />
            ))
          )}
        </ScrollArea>
      )}
    </Card>
  );
}

/**
 * The case file, in the four containers it is issued as.
 *
 * PDF and Word are renderers of one HTML string, not four independent writers — two writers
 * would drift, and the drift is invisible between documents meant to be comparable.
 */
function CaseExports({ channel }: { channel: ChannelDetail }) {
  const base = `/api/channels/${channel.channel_id}/report`;
  const [formats, setFormats] = useState<ReportFormat[]>([]);

  // Asked once, before the buttons are drawn. PDF needs a browser on the server and the
  // deployment may not have one; a link that answers 503 on click is a worse answer than a
  // control that says why up front.
  useEffect(() => {
    investigation.reportFormats().then((r) => setFormats(r.formats)).catch(() => setFormats([]));
  }, []);

  const why = (name: string) => formats.find((f) => f.format === name && !f.available)?.why ?? null;

  return (
    <div className="flex flex-wrap gap-2">
      <DownloadLink href={`${base}?format=pdf`} title="The report as issued"
                    unavailable={why("pdf")}>PDF</DownloadLink>
      <DownloadLink href={`${base}?format=docx`} unavailable={why("docx")}>Word</DownloadLink>
      <DownloadLink href={`${base}?format=html`} unavailable={why("html")}>HTML</DownloadLink>
      <DownloadLink href={`${base}?format=json`} title="Every field, for a sister system"
                    unavailable={why("json")}>
        JSON
      </DownloadLink>
    </div>
  );
}
