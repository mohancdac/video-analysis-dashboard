import { useEffect, useRef } from "react";
import type { GraphEdgeInput, GraphNodeInput } from "./NetworkGraph";
import { DataSet } from "vis-data";
import { Network } from "vis-network";
import type { Options } from "vis-network";

/**
 * The vis-network implementation, loaded on demand.
 *
 * Its own module so `vis-network` becomes its own chunk: it is 540 kB, and Login and Reverse
 * Lookup have no graph on them.
 *
 * The discovery network, drawn by vis-network.
 *
 * The same engine the old console drew through pyvis, so the layout an analyst already reads
 * behaves the same way rather than merely equivalently.
 *
 * Colours are read from the stylesheet at mount rather than written here: vis paints on a
 * canvas, which Tailwind classes cannot reach, and a second palette in this file is exactly
 * the drift `tailwind.config.js` exists to stop.
 */
/**
 * One palette entry, from the stylesheet.
 *
 * No fallback on purpose. The tokens are declared in our own `:root`, so an empty value means
 * the stylesheet did not load at all — in which case the whole page is unstyled and a hex
 * written here would only hide that behind one correctly-coloured graph. It would also be a
 * second definition of a colour, which is what the token file exists to prevent.
 */
function token(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export default function NetworkGraphCanvas({
  nodes, edges, showLabels, onSelect, height = 480, focus,
}: {
  nodes: GraphNodeInput[];
  edges: GraphEdgeInput[];
  showLabels: boolean;
  onSelect?: (id: string) => void;
  height?: number;
  /** The node this picture is ABOUT, drawn so it cannot be lost among its neighbours. */
  focus?: string;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const network = useRef<Network | null>(null);

  useEffect(() => {
    if (!holder.current) return;

    const ink = token("--graph-ink");
    const line = token("--graph-line");
    const page = token("--graph-page");
    const card = token("--graph-card");
    const bot = token("--graph-bot");
    const focusColour = token("--graph-focus");
    const bands: Record<string, string> = {
      high: token("--graph-high"),
      medium: token("--graph-medium"),
      low: token("--graph-low"),
      unassessed: token("--graph-none"),
      banned_only: token("--graph-none"),
    };

    const visNodes = new DataSet(
      nodes.map((n) => ({
        id: n.id,
        label: showLabels ? n.label : "",
        title: n.title,
        // Fill says whether we have READ it; the border says what we found. Two different
        // questions, and one colour cannot answer both.
        color: {
          background: n.crawled ? card : page,
          border: n.id === focus ? focusColour
                  : n.kind === "bot" ? bot
                  : bands[n.band] ?? bands.unassessed,
        },
        // The focused node is the one whose identity the reader already knows, so it is
        // drawn heaviest and in white — losing it in the middle of its own network is the
        // one failure this picture cannot afford.
        borderWidth: n.id === focus ? 4 : n.band === "high" ? 3 : n.band === "medium" ? 2 : 1,
        // Always an object, never `undefined`: vis reads `shapeProperties.borderDashes`
        // without checking, so omitting it throws rather than falling back to a default.
        //
        // A restriction is drawn as a dashed border, not a fill. A ban is an outcome, not a
        // risk level, and filling it would put it on the classifier's scale.
        shapeProperties: { borderDashes: n.banned ? [4, 3] : false },
        size: n.id === focus
          ? 26
          : n.kind === "channel" ? 14 + Math.min(18, Math.floor(n.members / 8000)) : 10,
        shape: n.kind === "channel" ? "dot" : n.kind === "bot" ? "triangle" : "diamond",
        font: { size: 11, color: ink, face: "sans-serif" },
      })),
    );

    const visEdges = new DataSet(
      edges.map((e, i) => ({
        id: i,
        from: e.from,
        to: e.to,
        title: e.title,
        // The raw count, scaled by vis across the whole set rather than clamped here.
        // Clamped at 5, a reference posted 236 times and one posted 5 drew identically —
        // every edge looked maximal and the picture said nothing about weight.
        value: Math.max(1, e.count),
        color: line,
        // A mention is the weakest reference the crawl records and is drawn as such.
        dashes: e.kind === "mention" ? true : e.kind === "link" ? [2, 4] : false,
      })),
    );

    const options: Options = {
      autoResize: true,
      height: `${height}px`,
      // vis says so itself at this size: "This network could not be positioned by this
      // version of the improved layout algorithm." It runs an expensive clustering pre-pass
      // and then gives up, so leaving it on costs seconds and buys nothing.
      layout: { improvedLayout: false },
      nodes: { borderWidthSelected: 3 },
      edges: {
        arrows: { to: { enabled: true, scaleFactor: 0.5 } },
        smooth: false,
        scaling: { min: 1, max: 7, label: false },
      },
      interaction: { hover: true, tooltipDelay: 120, navigationButtons: false },
      physics: {
        solver: "barnesHut",
        barnesHut: { gravitationalConstant: -8000, centralGravity: 0.3, springLength: 160,
                     springConstant: 0.04, damping: 0.4, avoidOverlap: 1 },
        maxVelocity: 30,
        minVelocity: 0.75,
        // Fewer iterations on a big graph, or stabilisation stalls the browser instead of
        // settling it.
        stabilization: { enabled: true, iterations: nodes.length > 120 ? 100 : 220, fit: true },
      },
    };

    const instance = new Network(holder.current, { nodes: visNodes, edges: visEdges }, options);
    network.current = instance;
    // Freeze once settled. Left running, the layout oscillates indefinitely and reads as the
    // page being busy.
    instance.once("stabilizationIterationsDone", () => {
      instance.setOptions({ physics: false });
      // Explicitly, after physics stops. `stabilization.fit` fits mid-settle, so on a wide
      // short canvas the layout ended up bunched into one corner with the width unused.
      instance.fit({ animation: false });
    });
    if (onSelect) {
      instance.on("selectNode", (event: { nodes: string[] }) => {
        if (event.nodes[0]) onSelect(String(event.nodes[0]));
      });
    }
    return () => {
      instance.destroy();
      network.current = null;
    };
  }, [nodes, edges, showLabels, height, onSelect, focus]);

  return (
    <div
      ref={holder}
      style={{ height }}
      className="w-full rounded border border-surface-line bg-surface-page"
    />
  );
}
