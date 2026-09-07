/**
 * Everything the crawl has pulled out of the messages, at a glance.
 *
 * These are the denominators an absence is read against. "No wallet match" means one thing
 * against 28,650 collected and something completely different against zero, which is why
 * Reverse Lookup quotes the count beside every empty section. This panel is where an operator
 * sees those totals without running a search.
 *
 * Ordered by what an investigator reaches for, not by size: the identifiers that connect
 * channels to each other and to money come first, the corpus totals last.
 */
import type { ControlOverview } from "@/lib/api";
import { Card, CardHeader, Metric } from "@/components";

/** Label, key in the payload, and what the number is actually counting. */
const KINDS: { key: string; label: string; hint: string }[] = [
  { key: "domains", label: "Websites", hint: "distinct hosts linked to" },
  { key: "urls", label: "URLs", hint: "full links, including duplicates of a host" },
  { key: "wallets", label: "Crypto wallets", hint: "addresses posted in messages" },
  { key: "phones", label: "Phone numbers", hint: "never assumed a country code" },
  { key: "emails", label: "Emails", hint: "addresses posted in messages" },
  { key: "bots", label: "Bots", hint: "recorded, never crawled" },
  { key: "messages", label: "Messages", hint: "stored as evidence" },
  { key: "edges", label: "References", hint: "channel-to-channel links, mentions, forwards" },
];

export function EntityPanel({ data }: { data: ControlOverview }) {
  const known = KINDS.filter((k) => data.entities[k.key] !== undefined);
  if (known.length === 0) return null;

  return (
    <Card>
      <CardHeader
        title="What has been extracted"
        action={
          <span className="text-sm text-ink-faint">across every channel read so far</span>
        }
      />
      <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
        {known.map((k) => (
          <Metric
            key={k.key}
            label={k.label}
            value={(data.entities[k.key] ?? 0).toLocaleString()}
            hint={k.hint}
          />
        ))}
      </div>
      <p className="px-4 pb-4 text-sm text-ink-faint">
        These are the totals an empty search is read against. Nothing here is deduplicated
        across channels. the same wallet posted by four channels counts once as a wallet and
        four times as evidence. Search any of them on Reverse Lookup.
      </p>
    </Card>
  );
}
