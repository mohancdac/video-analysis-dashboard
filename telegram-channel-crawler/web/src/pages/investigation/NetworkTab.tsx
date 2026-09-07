/**
 * Who this channel references, who references it, and the group it sits in.
 *
 * Inbound is often the more telling half: a high-risk channel pointing *here* is how this one
 * was recruited into the network.
 */
import { useEffect, useMemo, useState } from "react";
import type { ChannelNetwork, Cluster, Promotion } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Banner, Card, CardHeader, Checkbox, EmptyState, EntityRow, Loading, Metric, MetricRow, Mono,
  NetworkGraph, RiskBadge, ScrollArea, Table, type Column, type GraphEdgeInput,
  type GraphNodeInput,
} from "@/components";

export function NetworkTab({ channelId, onOpen }: {
  channelId: number;
  onOpen: (id: number) => void;
}) {
  const [net, setNet] = useState<ChannelNetwork | null>(null);
  const [cluster, setCluster] = useState<Cluster | null>(null);
  const [promos, setPromos] = useState<{ outbound: Promotion[]; inbound: Promotion[] } | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    setNet(null);
    setCluster(null);
    Promise.all([
      investigation.network(channelId),
      investigation.cluster(channelId),
      investigation.promotions(channelId),
    ])
      .then(([n, c, p]) => { setNet(n); setCluster(c); setPromos(p); setFailed(null); })
      .catch((e) => setFailed(e instanceof Error ? e.message : "Could not read the network."));
  }, [channelId]);

  if (failed) return <Banner tone="error">{failed}</Banner>;
  if (!net || !cluster) return <Loading label="Reading the reference network" />;

  const outTargets = new Set(net.outbound.filter((e) => e.target_id).map((e) => e.target_id));
  const inSources = new Set(net.inbound.map((r) => r.from_channel_id));
  const unresolved = net.outbound.filter((e) => !e.target_id);

  const name = (id: number | null) => {
    const node = id === null ? undefined : net.nodes[String(id)];
    return node?.title || (node?.username ? `@${node.username}` : `channel ${id}`);
  };

  return (
    <div className="space-y-5">
      <MetricRow>
        <Metric label="Points at" value={outTargets.size} />
        <Metric label="Pointed at by" value={inSources.size}
                hint="Often the more telling direction" />
        <Metric label="Unresolved refs" value={unresolved.length}
                hint="Seen but never resolved: a person, or a channel not reached yet" />
        <Metric label="Forwards" value={net.outbound.filter((e) => e.edge_type === "forward").length} />
      </MetricRow>

      <div className="grid gap-5 xl:grid-cols-2">
        <Card className="p-4">
          <CardHeader title="Outbound: what this channel points to" />
          <ScrollArea className="mt-3 space-y-1.5 pr-1">
            {net.outbound.length === 0 ? (
              <EmptyState kind="crawl" title="No references"
                          detail="Nothing in the stored messages points at another channel." />
            ) : (
              net.outbound.map((e, i) => (
                <EntityRow
                  key={i}
                  label={e.target_id ? name(e.target_id) : `@${e.ref_key}`}
                  meta={`${e.edge_type} · ${e.count}×`}
                  tag={e.target_id ? undefined : "unresolved"}
                  trailing={
                    e.target_id ? (
                      <RiskBadge
                        risk={{ score: net.nodes[String(e.target_id)]?.risk_score ?? null,
                                classification: null }}
                        compact
                      />
                    ) : undefined
                  }
                  onOpen={e.target_id ? () => onOpen(e.target_id!) : undefined}
                />
              ))
            )}
          </ScrollArea>
        </Card>

        <Card className="p-4">
          <CardHeader title="Inbound: who points at this channel" />
          <p className="pt-2 text-sm text-ink-faint">
            A high-risk channel pointing here is how this one was recruited into the network.
          </p>
          <ScrollArea className="mt-3 space-y-1.5 pr-1">
            {net.inbound.length === 0 ? (
              <EmptyState kind="crawl" title="Nothing points here"
                          detail="No stored channel reference names this one." />
            ) : (
              net.inbound.map((r, i) => (
                <EntityRow
                  key={i}
                  label={name(r.from_channel_id)}
                  meta={`${r.edge_type} · ${r.count}×`}
                  trailing={
                    <RiskBadge
                      risk={{ score: net.nodes[String(r.from_channel_id)]?.risk_score ?? null,
                              classification: null }}
                      compact
                    />
                  }
                  onOpen={() => onOpen(r.from_channel_id)}
                />
              ))
            )}
          </ScrollArea>
        </Card>
      </div>

      <ClusterGraph cluster={cluster} channelId={channelId} onOpen={onOpen} />
      <ClusterPanel cluster={cluster} onOpen={onOpen} />
      {promos && <PromotionsPanel promos={promos} onOpen={onOpen} />}
    </div>
  );
}

/**
 * The neighbourhood drawn as a graph, centred on the channel being investigated.
 *
 * The **induced subgraph**, not a star: the edges are references between the neighbours as
 * well as from the centre, which is the only way to see that two of them cite each other. A
 * star cannot show a cluster at all — it shows a list with lines on it.
 */
function ClusterGraph({ cluster, channelId, onOpen }: {
  cluster: Cluster;
  channelId: number;
  onOpen: (id: number) => void;
}) {
  const [labels, setLabels] = useState(true);
  const [communityOnly, setCommunityOnly] = useState(false);

  const community = new Set(cluster.community);
  const keep = (id: number) =>
    !communityOnly || id === channelId || community.has(id);

  const edges = useMemo<GraphEdgeInput[]>(
    () =>
      cluster.edges
        .filter((e) => keep(e.from_channel_id) && keep(e.target))
        .map((e) => ({
          from: String(e.from_channel_id),
          to: String(e.target),
          kind: "reference",
          count: e.count,
          title: `${e.count} reference(s)`,
        })),
    [cluster.edges, communityOnly],
  );

  const nodes = useMemo<GraphNodeInput[]>(() => {
    const drawn = new Set<string>();
    for (const e of edges) { drawn.add(e.from); drawn.add(e.to); }
    drawn.add(String(channelId));
    return [...drawn].map((id) => {
      const n = cluster.nodes[id];
      return {
        id,
        label: (n?.title ?? (n?.username ? `@${n.username}` : id)).slice(0, 20),
        title:
          `${n?.title ?? "Untitled"}\n@${n?.username ?? "private"}\n` +
          `${(n?.member_count ?? 0).toLocaleString()} members\n` +
          `risk ${n?.risk_score ?? 0}/100` +
          (Number(id) === channelId ? "\nthis channel" : "") +
          (community.has(Number(id)) ? "\nin its cluster" : ""),
        band: n?.band ?? "unassessed",
        banned: Boolean(n?.banned),
        crawled: Boolean(n?.last_crawled),
        members: n?.member_count ?? 0,
        kind: "channel" as const,
      };
    });
  }, [edges, cluster.nodes, channelId]);

  if (cluster.edges.length === 0) {
    return (
      <Card className="p-4">
        <CardHeader title="The neighbourhood" />
        <div className="mt-3">
          <EmptyState
            kind="crawl"
            title="Nothing to draw"
            detail="No references run between this channel's neighbours, so there is no local network, only whatever this one points at directly."
          />
        </div>
      </Card>
    );
  }

  return (
    <Card className="p-4">
      <CardHeader
        title="The neighbourhood"
        action={
          <span className="text-sm text-ink-faint">
            {nodes.length} channels · {edges.length} references
          </span>
        }
      />
      <p className="pt-2 text-sm text-ink-faint">
        References <span className="text-ink-body">between</span> the neighbours, not only
        from this channel, which is the only way to see that two of them cite each other.
        The white node is the channel you are reading; click any other to open it.
      </p>
      <div className="mt-3 flex flex-wrap gap-4">
        <Checkbox label="Labels" checked={labels}
                  onChange={(e) => setLabels(e.target.checked)} />
        <Checkbox
          label="Its cluster only"
          checked={communityOnly}
          onChange={(e) => setCommunityOnly(e.target.checked)}
          hint="Hides neighbours Louvain put in a different community."
        />
      </div>
      <div className="mt-3">
        <NetworkGraph
          nodes={nodes}
          edges={edges}
          showLabels={labels}
          focus={String(channelId)}
          height={520}
          onSelect={(id) => Number(id) !== channelId && onOpen(Number(id))}
        />
      </div>
      <div className="mt-3 flex flex-wrap gap-x-5 gap-y-1.5 text-sm text-ink-faint">
        <span>White: this channel</span>
        <span>Border: risk band</span>
        <span>Dashed: restricted by Telegram</span>
        <span>Filled: crawled · hollow: not read yet</span>
        <span>Thickness: how often the reference was posted</span>
      </div>
    </Card>
  );
}

function ClusterPanel({ cluster, onOpen }: { cluster: Cluster; onOpen: (id: number) => void }) {
  const kinds = Object.entries(cluster.shared);
  return (
    <Card className="p-4">
      <CardHeader title="The group it sits in" />
      <p className="pt-2 text-sm text-ink-faint">
        Communities are detected with Louvain over the two-hop neighbourhood, weighted by how
        often each reference was posted. Density near 1.0 means everyone references everyone
        else: a tightly run group rather than a loose chain of shout-outs.
      </p>
      <div className="mt-3">
        <MetricRow>
          <Metric label="Neighbourhood" value={cluster.size} />
          <Metric label="Its cluster" value={cluster.community.length} />
          <Metric label="Density" value={cluster.density.toFixed(2)} />
          <Metric label="Mutual pairs" value={cluster.mutual.length}
                  hint="Both cite each other: the operators know each other" />
        </MetricRow>
      </div>

      {cluster.peers.length === 0 ? (
        <p className="mt-3 text-base text-ink-muted">
          This channel sits alone in its community, with no tight group around it.
        </p>
      ) : (
        <ScrollArea className="mt-3 space-y-1.5 pr-1">
          {cluster.peers.map((p) => (
            <EntityRow
              key={p.channel_id}
              label={p.title || (p.username ? `@${p.username}` : `channel ${p.channel_id}`)}
              meta={cluster.mutual.some((m) => m.includes(p.channel_id)) ? "mutual" : "in cluster"}
              trailing={<RiskBadge risk={{ score: p.risk_score, classification: null }} compact />}
              onOpen={() => onOpen(p.channel_id)}
            />
          ))}
        </ScrollArea>
      )}

      <div className="mt-4">
        <h3 className="text-md font-semibold text-ink-body">Shared infrastructure</h3>
        {kinds.length === 0 ? (
          <p className="mt-1 text-base text-ink-muted">
            No shared operators, bots, domains, wallets or UPI IDs: the link is references
            only. That is a weaker claim than a cluster on its own suggests.
          </p>
        ) : (
          <>
            <p className="mt-1 text-sm text-ink-faint">
              The same thing on both sides. This is the hard evidence behind the cluster: a
              shared payment identifier most of all.
            </p>
            <div className="mt-2 space-y-3">
              {kinds.map(([label, rows]) => (
                <div key={label}>
                  <div className="text-sm font-semibold text-ink-muted">
                    {label}: {rows.length} shared
                  </div>
                  <ScrollArea height={160} className="mt-1 space-y-1 pr-1">
                    {rows.map((r) => (
                      <div key={r.value} className="text-base">
                        <Mono className="text-ink-body">{r.value}</Mono>
                        <span className="text-ink-faint"> · with {r.peers.length} peer(s)</span>
                      </div>
                    ))}
                  </ScrollArea>
                </div>
              ))}
            </div>
          </>
        )}
      </div>
    </Card>
  );
}

function PromotionsPanel({ promos, onOpen }: {
  promos: { outbound: Promotion[]; inbound: Promotion[] };
  onOpen: (id: number) => void;
}) {
  if (promos.outbound.length === 0 && promos.inbound.length === 0) return null;

  const columns: Column<Promotion>[] = [
    {
      key: "who",
      header: "Channel",
      render: (p) =>
        p.from_channel_id ? (
          <EntityRow
            label={p.src_username ? `@${p.src_username}` : p.src_title || `channel ${p.from_channel_id}`}
            onOpen={() => onOpen(p.from_channel_id!)}
          />
        ) : (
          <Mono className="text-ink-body">@{p.ref_key}</Mono>
        ),
    },
    { key: "claim", header: "Claim", width: "130px",
      render: (p) => (p.promo_kind === "backup" ? "explicit backup" : "hint") },
    { key: "confidence", header: "Confidence", align: "right", width: "110px",
      render: (p) => (p.confidence ?? 0).toFixed(2) },
    { key: "phrase", header: "Phrase", render: (p) => p.keyword ?? "—" },
    { key: "evidence", header: "Evidence",
      render: (p) => <span className="text-ink-faint">{p.snippet ?? ""}</span> },
  ];

  return (
    <Card className="p-4">
      <CardHeader title="Backup / successor channels" />
      <p className="pt-2 text-sm text-ink-faint">
        References whose wording marks the target as a replacement: where traffic moves when
        this one is banned. Each row keeps the message it came from, so you can judge the call.
      </p>
      {promos.inbound.length > 0 && (
        <Banner tone="warning">
          This channel is advertised as a backup by{" "}
          {new Set(promos.inbound.map((p) => p.from_channel_id)).size} other channel(s). It is
          somebody's fallback, so expect it to go active when they are taken down, and worth
          watching even if it is empty today.
        </Banner>
      )}
      <div className="mt-3 space-y-4">
        {promos.inbound.length > 0 && (
          <Table columns={columns} rows={promos.inbound} rowKey={(p) => JSON.stringify(p)}
                 empty={null} maxHeight={260} />
        )}
        {promos.outbound.length > 0 && (
          <div>
            <h3 className="mb-1.5 text-md font-semibold text-ink-body">
              This channel names these as its own backups
            </h3>
            <Table columns={columns} rows={promos.outbound} rowKey={(p) => JSON.stringify(p)}
                   empty={null} maxHeight={260} />
          </div>
        )}
      </div>
    </Card>
  );
}
