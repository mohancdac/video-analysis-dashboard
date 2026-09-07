/**
 * The permanent seed registry.
 *
 * `crawl.seeds` answers a different question from the queue: not whether something is being
 * worked on, but **who asked for this, when, how many times, and what became of it**. It
 * survives the dataset being reset and the channel being banned, which is exactly when
 * reconstructing that history from live data fails.
 */
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, seeds as seedsApi, type Seed } from "@/lib/api";
import { useToasts } from "@/lib/useToasts";
import {
  Button,
  Card,
  CardHeader,
  Column,
  EmptyState,
  Field,
  Loading,
  Mono,
  PageHeader,
  Select,
  Table,
  ToastStack,
  PANEL_HEIGHT,
} from "@/components";

const FILTERS = [
  { value: "", label: "All" },
  { value: "QUEUED", label: "Waiting" },
  { value: "RESOLVED", label: "Resolved" },
  { value: "FAILED", label: "Failed" },
  { value: "NOT_A_CHANNEL", label: "Not a channel" },
];

const STATUS_LABEL: Record<string, string> = {
  QUEUED: "Waiting",
  RESOLVED: "Resolved",
  FAILED: "Failed",
  NOT_A_CHANNEL: "Not a channel",
};

function date(value: string | null) {
  if (!value) return "—";
  return value.slice(0, 16).replace("T", " ");
}

export function Seeds() {
  const [listing, setListing] = useState<{ counts: Record<string, number>; seeds: Seed[] } | null>(null);
  const [loading, setLoading] = useState(true);
  const [status, setStatus] = useState("");
  const [query, setQuery] = useState("");
  const [seed, setSeed] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const { messages, push, dismiss } = useToasts();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setListing(await seedsApi.list({ status, q: query }));
    } catch (error) {
      push("error", error instanceof Error ? error.message : "Could not load the registry.");
    } finally {
      setLoading(false);
    }
  }, [status, query, push]);

  useEffect(() => {
    void load();
  }, [load]);

  async function onAdd(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await seedsApi.add(seed.trim(), note.trim());
      // Never a bare "Done": the message names what was queued, and it is the only trace left
      // once the toast fades.
      push("ok", result.message);
      setSeed("");
      setNote("");
      await load();
    } catch (error) {
      push("error", error instanceof ApiError ? error.message : "Could not add that seed.");
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<Seed>[] = [
    {
      key: "seed",
      header: "Seed",
      render: (row) => (
        <div>
          <Mono className="text-ink-head">{row.identifier}</Mono>
          <div className="mt-0.5 text-xs text-ink-faint">
            {row.kind === "PRIVATE_INVITE" ? "invite" : "username"}
            {row.channel_id !== null && (
              <>
                {" · "}
                <Mono className="text-ink-faint">{row.channel_id}</Mono>
              </>
            )}
          </div>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      render: (row) => (
        <span className="text-ink-body">{STATUS_LABEL[row.status ?? ""] ?? row.status ?? "—"}</span>
      ),
    },
    {
      key: "who",
      header: "Nominated by",
      render: (row) => (
        <div>
          <span className="text-ink-body">{row.first_added_by || "—"}</span>
          <div className="mt-0.5 text-xs text-ink-faint">{date(row.first_added_at)}</div>
        </div>
      ),
    },
    {
      key: "times",
      header: "Submissions",
      align: "right",
      // Two analysts independently naming the same channel is the cheapest corroboration this
      // system has, so the count is a column rather than a detail.
      render: (row) => <Mono className="text-ink-body">{row.times_submitted}</Mono>,
    },
    {
      key: "why",
      header: "Outcome",
      render: (row) => (
        <span className="text-ink-muted">{row.note || row.why || "—"}</span>
      ),
    },
  ];

  const total = listing?.counts.total ?? 0;
  const filtered = status || query;

  return (
    <>
      <PageHeader
        title="Seeds"
        subtitle="Targets a person named, and what became of each. Survives a dataset reset and the channel being banned, which is exactly when reconstructing this from live data fails."
      />

      <Card className="mb-6">
        <CardHeader title="Add a seed" />
        <form className="flex items-end gap-3 p-4" onSubmit={onAdd}>
          <div className="w-96">
            <Field
              label="Channel handle, t.me link or invite"
              value={seed}
              onChange={(e) => setSeed(e.target.value)}
              placeholder="@some_channel"
            />
          </div>
          <div className="flex-1">
            <Field
              label="Note (optional)"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              placeholder="Why this target is worth crawling"
            />
          </div>
          <Button type="submit" variant="primary" disabled={busy || !seed.trim()}>
            {busy ? "Adding" : "Add seed"}
          </Button>
        </form>
      </Card>

      <div className="mb-4 flex items-end gap-3">
        <div className="w-48">
          <Select
            label="Show"
            options={FILTERS}
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          />
        </div>
        <div className="w-72">
          <Field
            label="Search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="part of a handle"
          />
        </div>
        <span className="pb-2.5 text-base text-ink-faint">
          {listing ? `${listing.seeds.length} of ${total} registered` : ""}
        </span>
      </div>

      {loading && !listing ? (
        <Loading label="Reading the registry" />
      ) : (
        <Table
          maxHeight={PANEL_HEIGHT}
          columns={columns}
          rows={listing?.seeds ?? []}
          rowKey={(row) => row.identifier}
          empty={
            filtered ? (
              <EmptyState
                kind="query"
                title="No seed matches this filter"
                detail={`Nothing among the ${total} registered seeds matches. That is a statement about the filter, not about the crawl.`}
              />
            ) : (
              <EmptyState
                kind="crawl"
                title="No seeds registered"
                detail="Nobody has nominated a target yet."
                note="A seed steers the crawl from its first worker start. An analyst's one-off launch is recorded here too, but does not become a crawl root."
              />
            )
          }
        />
      )}

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}
