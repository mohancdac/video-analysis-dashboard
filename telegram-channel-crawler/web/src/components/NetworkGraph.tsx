import { Suspense, lazy } from "react";
import { Loading } from "./Loading";

/**
 * The discovery network.
 *
 * A thin wrapper: the vis-network implementation is 540 kB and is loaded only when a graph is
 * actually drawn, so every other screen ships without it.
 */
export interface GraphNodeInput {
  id: string;
  label: string;
  title: string;
  /** high | medium | low | unassessed | banned_only — the server's own bucket. */
  band: string;
  banned: boolean;
  /** Whether the messages have been read. Fill answers this; the border answers the risk. */
  crawled: boolean;
  members: number;
  kind: "channel" | "bot" | "reference";
}

export interface GraphEdgeInput {
  from: string;
  to: string;
  kind: string;
  count: number;
  title: string;
}

const Canvas = lazy(() => import("./NetworkGraphCanvas"));

export function NetworkGraph(props: {
  nodes: GraphNodeInput[];
  edges: GraphEdgeInput[];
  showLabels: boolean;
  onSelect?: (id: string) => void;
  height?: number;
  /** The node this picture is about. Drawn white and heaviest. */
  focus?: string;
}) {
  return (
    <Suspense fallback={<Loading label="Loading the graph engine" />}>
      <Canvas {...props} />
    </Suspense>
  );
}
