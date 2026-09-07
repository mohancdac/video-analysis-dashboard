/**
 * The discovery network, with the controls that decide what is drawn.
 *
 * Filtering and capping happen on the server. What this owns is saying so: `shown` against
 * `total_matching` is the difference between a small network and a capped view of a large one.
 */
import { useEffect, useMemo, useState } from "react";
import type { GraphData } from "@/lib/api";
import { dashboard } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, Checkbox, Field, Loading, NetworkGraph, Slider,
  type GraphEdgeInput, type GraphNodeInput,
} from "@/components";

const EDGE_LABEL: Record<string, string> = {
  forward: "Forward: a post republished from another channel",
  link: "Link: a deliberate t.me share",
  mention: "Mention: a bare @handle, the weakest reference",
  whatsapp: "WhatsApp: a group or contact link",
  bot: "Bot: shared infrastructure, one node per bot",
};

export function GraphPanel({ onOpen }: { onOpen: (channelId: number) => void }) {
  const [minRisk, setMinRisk] = useState(0);
  const [limit, setLimit] = useState(200);
  const [q, setQ] = useState("");
  const [channelsOnly, setChannelsOnly] = useState(true);
  const [kinds, setKinds] = useState<string[]>(["forward", "link", "mention", "whatsapp"]);
  const [labels, setLabels] = useState(true);
  const [data, setData] = useState<GraphData | null>(null);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [drawn, setDrawn] = useState(false);

  useEffect(() => {
    if (!drawn) return;
    setLoading(true);
    dashboard
      .graph({ minRisk, limit, q, channelsOnly, edgeTypes: kinds })
      .then((result) => { setData(result); setFailed(null); })
      .catch((e) => setFailed(e instanceof Error ? e.message : "Could not read the graph."))
      .finally(() => setLoading(false));
  }, [drawn, minRisk, limit, q, channelsOnly, kinds]);

  const nodes = useMemo<GraphNodeInput[]>(() => {
    if (!data) return [];
    const channels = data.nodes.map((n) => ({
      id: String(n.channel_id),
      label: (n.title ?? n.username ?? String(n.channel_id)).slice(0, 20),
      title:
        `${n.title ?? "Untitled"}\n@${n.username ?? "private"}\n` +
        `${(n.member_count ?? 0).toLocaleString()} members\n` +
        `${n.classifier_result ?? "Unassessed"} · ${n.risk_score ?? 0}/100` +
        (n.banned ? "\nRestricted by Telegram" : ""),
      band: n.band,
      banned: n.banned,
      // `last_crawled`, not `status`. On these rows `status` is the liveness OBJECT, and
      // calling a string method on it threw inside this useMemo — which React answers by
      // unmounting the tree, so the whole console went blank rather than the graph failing.
      crawled: n.last_crawled !== null,
      members: n.member_count ?? 0,
      kind: "channel" as const,
    }));
    const others = data.other_nodes.map((o) => ({
      id: o.id,
      label: o.id.replace(/^bot:/, "").slice(0, 18),
      title: o.kind === "bot" ? `Bot: @${o.id.replace(/^bot:/, "")}` : `Reference: ${o.id}`,
      band: "unassessed",
      banned: false,
      crawled: false,
      members: 0,
      kind: o.kind as "bot" | "reference",
    }));
    return [...channels, ...others];
  }, [data]);

  const edges = useMemo<GraphEdgeInput[]>(
    () =>
      (data?.edges ?? []).map((e) => ({
        from: String(e.from_channel_id),
        to: String(e.target),
        kind: e.edge_type,
        count: e.count,
        title: `${e.edge_type} × ${e.count}\nfirst ${e.first_seen ?? "?"}\nlast ${e.last_seen ?? "?"}`,
      })),
    [data],
  );

  return (
    <Card>
      <CardHeader
        title="Network graph"
        action={
          data && (
            <span className="text-sm text-ink-faint">
              {data.shown.toLocaleString()} of {data.total_matching.toLocaleString()} matching ·{" "}
              {data.edges.length.toLocaleString()} of {data.edges_total.toLocaleString()} edges
            </span>
          )
        }
      />
      <div className="grid gap-4 px-4 py-4 lg:grid-cols-[280px_1fr]">
        <div className="space-y-4">
          <Slider
            label="Minimum risk" value={minRisk} onChange={setMinRisk} min={0} max={100} step={5}
            hint="On the effective score, so a channel an analyst escalated appears here."
          />
          <Slider
            label="Nodes drawn" value={limit} onChange={setLimit} min={50} max={800} step={50}
            hint="A rendering budget, not a filter; the tables below still see everything."
          />
          <Field
            label="Find a channel" value={q} onChange={(e) => setQ(e.target.value)}
            placeholder="title or @handle"
          />
          <Checkbox
            label="Channels only" checked={channelsOnly}
            onChange={(e) => {
              setChannelsOnly(e.target.checked);
              setKinds(e.target.checked ? kinds.filter((k) => k !== "bot") : kinds);
            }}
            hint="Hides users, bots and mentions nothing has resolved yet."
          />
          <Checkbox
            label="Labels on nodes" checked={labels}
            onChange={(e) => setLabels(e.target.checked)}
          />
          <fieldset>
            <legend className="mb-1.5 text-base text-ink-muted">Reference kinds</legend>
            <div className="space-y-1.5">
              {Object.entries(EDGE_LABEL).map(([kind, label]) => (
                <Checkbox
                  key={kind}
                  label={label.split(": ")[0] ?? kind}
                  hint={label.split(": ")[1]}
                  checked={kinds.includes(kind)}
                  disabled={kind === "bot" && channelsOnly}
                  onChange={(e) =>
                    setKinds(
                      e.target.checked ? [...kinds, kind] : kinds.filter((k) => k !== kind),
                    )
                  }
                />
              ))}
            </div>
          </fieldset>
        </div>

        <div>
          {!drawn ? (
            <div className="flex h-[480px] flex-col items-center justify-center gap-3 rounded border border-surface-line bg-surface-page px-6 text-center">
              <p className="max-w-md text-base text-ink-muted">
                The graph is drawn on demand. It is the one panel here that costs a second to
                build and a browser to lay out, so it is not loaded with the page.
              </p>
              <Button variant="primary" onClick={() => setDrawn(true)}>Draw the network</Button>
            </div>
          ) : loading && !data ? (
            <Loading label="Building the network" />
          ) : failed ? (
            <Banner tone="error">{failed}</Banner>
          ) : (
            <>
              <NetworkGraph
                nodes={nodes}
                edges={edges}
                showLabels={labels}
                onSelect={(id) => /^-?\d+$/.test(id) && onOpen(Number(id))}
              />
              <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-sm text-ink-faint">
                <span>Fill: filled = crawled, hollow = not read yet</span>
                <span>Border: risk band</span>
                <span>Dashed border: restricted by Telegram</span>
                <span>Size: member count</span>
                <span>Arrow: source discovered target</span>
              </div>
              {data && data.total_matching > data.shown && (
                <Banner tone="notice">
                  Drawing the {data.shown.toLocaleString()} highest-risk of{" "}
                  {data.total_matching.toLocaleString()} matching channels. Raise the minimum
                  risk to focus it, or the node budget to widen it. The tables below cover all
                  of them either way.
                </Banner>
              )}
            </>
          )}
        </div>
      </div>
    </Card>
  );
}
