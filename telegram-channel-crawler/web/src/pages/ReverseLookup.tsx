/**
 * Reverse lookup: paste anything, and find the channels behind it.
 *
 * **Answered per kind, never as one merged ranking.** An analyst arriving with a fragment
 * wants "which websites match, and who pushes them"; merging that with wallets, phone numbers
 * and message text into a single table buries every answer inside the others.
 */
import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError, search as searchApi, type SearchResult, type SearchRow } from "@/lib/api";
import { useToasts } from "@/lib/useToasts";
import {
  Banner,
  Button,
  Card,
  CardHeader,
  Checkbox,
  Column,
  EmptyState,
  Field,
  FileDrop,
  LivenessPill,
  Loading,
  Mono,
  PageHeader,
  RiskBadge,
  Table,
  TierBadge,
  ToastStack,
  HALF_PANEL_HEIGHT,
  PANEL_HEIGHT,
} from "@/components";

const SECTION_LABELS: Record<string, string> = {
  domain: "Websites",
  url: "Links",
  channel: "Channel names",
  wallet: "Crypto wallets",
  upi: "UPI IDs",
  phone: "Phone numbers",
  email: "Email addresses",
  message: "Message text",
  image: "Image text (OCR)",
};

/** Two kinds identify a channel rather than appearing in a post, so they have no message. */
const NO_MESSAGE = new Set(["channel"]);

function count(n: number) {
  return n.toLocaleString();
}

function SectionPanel({ section }: { section: SearchResult["sections"][number] }) {
  const label = SECTION_LABELS[section.kind] ?? section.kind;

  const columns: Column<SearchRow>[] = [
    {
      key: "value",
      header: "Value",
      render: (row) => (
        <div className="flex items-center gap-2">
          <Mono className="text-md text-ink-head">{row.value}</Mono>
          <TierBadge tier={row.tier} />
        </div>
      ),
    },
    {
      key: "mentions",
      header: "Mentions",
      align: "right",
      render: (row) => <Mono className="text-ink-body">{count(row.mentions)}</Mono>,
    },
    {
      key: "channels",
      header: "Channels",
      align: "right",
      render: (row) => <Mono className="text-ink-body">{count(row.channels)}</Mono>,
    },
    {
      key: "who",
      header: "Posted by",
      render: (row) => (
        <div className="flex flex-col gap-1">
          {row.promoting.slice(0, 4).map((c) => (
            <div key={c.channel_id} className="flex items-center gap-2">
              <span className="text-ink-body">{c.title || c.username || c.channel_id}</span>
              <RiskBadge
                compact
                risk={{
                  score: c.risk_score,
                  classification: c.classifier_result,
                  source: c.risk_source,
                  set_by: c.risk_set_by,
                }}
              />
            </div>
          ))}
          {/* Showing four and calling it four when there are 676 is the silent truncation
              everything else here avoids. The true count travels beside the list. */}
          {row.channels_total > row.promoting.slice(0, 4).length && (
            <span className="text-xs text-ink-faint">
              4 of {count(row.channels_total)} shown
            </span>
          )}
        </div>
      ),
    },
  ];

  return (
    <Card className="mb-4">
      <CardHeader
        title={
          <span className="flex items-baseline gap-2">
            {label}
            <span className="text-sm font-normal text-ink-faint">
              {section.searched
                ? `${count(section.total)} of ${count(section.corpus)} collected`
                : "not searched"}
            </span>
          </span>
        }
      />
      <div className="p-4">
        {!section.searched ? (
          <EmptyState
            kind="not-searched"
            title="Not searched"
            detail="This section is opt-in and was not requested."
            note="Weaker than an empty result: nobody looked, so nothing here can be read as absence."
          />
        ) : section.rows.length === 0 ? (
          <EmptyState
            // A kind with 33,859 values and a kind with 7 are both capable of returning
            // nothing, and only one of those is a statement about the query.
            kind={section.corpus > 0 ? "query" : "crawl"}
            title={`No ${label.toLowerCase()} match`}
            detail={section.note || `Nothing matched, out of ${count(section.corpus)} collected.`}
            note={
              section.corpus === 0
                ? "Nothing of this kind has been collected, so the miss says nothing about the value."
                : undefined
            }
          />
        ) : (
          <>
            <Table
              columns={columns}
              rows={section.rows}
              rowKey={(row) => `${row.kind}:${row.value}`}
              empty={null}
              maxHeight={PANEL_HEIGHT}
            />
            {section.total > section.rows.length && (
              <p className="mt-2.5 text-sm text-ink-faint">
                Showing {count(section.rows.length)} of {count(section.total)} matches.
              </p>
            )}
            {NO_MESSAGE.has(section.kind) && (
              <p className="mt-2.5 text-sm text-ink-faint">
                These identify a channel rather than appearing in a post, so there is no
                message to point at.
              </p>
            )}
          </>
        )}
      </div>
    </Card>
  );
}

export function ReverseLookup() {
  const [query, setQuery] = useState("");
  const [subdomains, setSubdomains] = useState(true);
  const [messageText, setMessageText] = useState(false);
  const [result, setResult] = useState<SearchResult | null>(null);
  const [busy, setBusy] = useState(false);
  const { messages, push, dismiss } = useToasts();

  async function run(action: () => Promise<SearchResult>) {
    setBusy(true);
    try {
      setResult(await action());
    } catch (error) {
      push("error", error instanceof ApiError ? error.message : "The search failed.");
    } finally {
      setBusy(false);
    }
  }

  const onSearch = (event: FormEvent) => {
    event.preventDefault();
    void run(() => searchApi.run(query.trim(), { subdomains, messageText }));
  };

  return (
    <>
      <PageHeader
        title="Reverse Lookup"
        subtitle="Paste a website, wallet, UPI ID, phone number, handle or hash. Every kind is swept at once and answered separately. A merged ranking would bury each answer inside the others."
      />

      <Card className="mb-5">
        <form className="flex flex-col gap-4 p-4" onSubmit={onSearch}>
          <div className="flex items-end gap-3">
            <div className="flex-1">
              <Field
                label="Search"
                value={query}
                autoFocus
                onChange={(e) => setQuery(e.target.value)}
                placeholder="1xbet.com · TXn8s… · 9876543210 · @handle"
              />
            </div>
            <Button type="submit" variant="primary" disabled={busy || !query.trim()}>
              {busy ? "Searching" : "Search"}
            </Button>
          </div>
          <div className="flex gap-8">
            <Checkbox
              label="Include subdomains"
              checked={subdomains}
              onChange={(e) => setSubdomains(e.target.checked)}
              hint="Suppressed for IP addresses, and when a website is not the best reading."
            />
            <Checkbox
              label="Search message text and image OCR"
              checked={messageText}
              onChange={(e) => setMessageText(e.target.checked)}
              hint="A sequential scan over the whole corpus, about a second. Off by default so six analysts do not each pay for it."
            />
          </div>
        </form>
      </Card>

      {busy && !result && <Loading label="Sweeping every kind" />}

      {result && (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-1.5 text-base text-ink-faint">
            {result.readings.length > 0 && (
              <span>
                Read as{" "}
                {result.readings.map((r, i) => (
                  <span key={r.kind}>
                    {i > 0 && ", "}
                    <span className="text-ink-body">{r.why}</span>
                  </span>
                ))}
              </span>
            )}
            <span>
              swept <Mono className="text-ink-muted">{count(result.searched)}</Mono> indexed
              values
            </span>
            {result.sha256 && (
              <span>
                sha256 <Mono className="text-ink-muted">{result.sha256.slice(0, 16)}…</Mono>
              </span>
            )}
          </div>

          {result.note && (
            <div className="mb-4">
              <Banner tone="notice">{result.note}</Banner>
            </div>
          )}
          {result.notes.map((note) => (
            <div key={note} className="mb-4">
              <Banner tone="warning">{note}</Banner>
            </div>
          ))}

          {result.sections.map((section) => (
            <SectionPanel key={section.kind} section={section} />
          ))}

          <Card className="mb-4">
            <CardHeader
              title={
                <span className="flex items-baseline gap-2">
                  Channels behind the matches
                  <span className="text-sm font-normal text-ink-faint">
                    {count(result.channels.length)}
                  </span>
                </span>
              }
            />
            <div className="p-4">
              <Table
                maxHeight={PANEL_HEIGHT}
                columns={[
                  {
                    key: "channel",
                    header: "Channel",
                    render: (c) => (
                      <div>
                        <span className="text-ink-head">{c.title || "Untitled"}</span>
                        <div className="mt-0.5">
                          <Mono className="text-ink-faint">
                            {c.username ? `@${c.username}` : c.channel_id}
                          </Mono>
                        </div>
                      </div>
                    ),
                  },
                  {
                    key: "risk",
                    header: "Risk",
                    render: (c) => (
                      <RiskBadge
                        risk={{
                          score: c.risk_score,
                          classification: c.classifier_result,
                          source: c.risk_source,
                          set_by: c.risk_set_by,
                        }}
                      />
                    ),
                  },
                  {
                    key: "live",
                    header: "Still up?",
                    render: (c) => (
                      <LivenessPill
                        status={{
                          state: c.status_state ?? "unchecked",
                          checked_at: c.status_checked_at ?? null,
                          checked_by: c.status_checked_by ?? null,
                        }}
                      />
                    ),
                  },
                  {
                    key: "members",
                    header: "Members",
                    align: "right",
                    render: (c) => (
                      <Mono className="text-ink-body">
                        {c.member_count === null ? "—" : count(c.member_count)}
                      </Mono>
                    ),
                  },
                ]}
                rows={result.channels.slice(0, 100)}
                rowKey={(c) => c.channel_id}
                empty={
                  <EmptyState
                    kind="query"
                    title="No channel carries any of these"
                    detail={`Swept ${count(result.searched)} indexed values and matched nothing, so nothing points back to a channel.`}
                  />
                }
              />
              {result.channels.length > 100 && (
                <p className="mt-2.5 text-sm text-ink-faint">
                  Showing 100 of {count(result.channels.length)}.
                </p>
              )}
            </div>
          </Card>

          {result.shared.length > 0 && (
            <Card className="mb-4">
              <CardHeader title="What else these channels share" />
              <div className="p-4">
                <p className="mb-3 text-sm text-ink-faint">
                  Ranked by exclusivity: matched channels divided by channels anywhere. Ranked
                  on the raw count, every crypto lookup returns the same handful of platforms
                  that say nothing about <em>this</em> group.
                </p>
                <Table
                  maxHeight={HALF_PANEL_HEIGHT}
                  columns={[
                    {
                      key: "value",
                      header: "Value",
                      render: (s) => <Mono className="text-ink-head">{s.value_norm}</Mono>,
                    },
                    {
                      key: "kind",
                      header: "Kind",
                      render: (s) => <span className="text-ink-muted">{s.kind}</span>,
                    },
                    {
                      key: "channels",
                      header: "Channels",
                      align: "right",
                      render: (s) => <Mono className="text-ink-body">{count(s.channels)}</Mono>,
                    },
                  ]}
                  rows={result.shared.slice(0, 25)}
                  rowKey={(s) => `${s.kind}:${s.value_norm}`}
                  empty={null}
                />
              </div>
            </Card>
          )}
        </>
      )}

      <Card>
        <CardHeader title="Search by file" />
        <div className="grid gap-6 p-4 md:grid-cols-2">
          <FileDrop
            label="Image"
            accept="image/*"
            busy={busy}
            note="Which channels posted this exact image. Matches the exact file, so a re-encoded, cropped or watermarked copy hashes differently and a miss means this file is not in the corpus, not that the picture was never posted."
            onFile={(file) => void run(() => searchApi.byFile("image", file))}
          />
          <FileDrop
            label="APK"
            accept=".apk"
            busy={busy}
            note="Which channels handed out this exact build. These operators rebuild per affiliate with the referral code baked in, so the same app from a different affiliate hashes differently."
            onFile={(file) => void run(() => searchApi.byFile("apk", file))}
          />
        </div>
      </Card>

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}
