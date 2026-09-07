/**
 * The dataset at a glance: what has been found, how it is banded, and how it connects.
 *
 * Assembled from four panels, each its own file. The screen owns the numbers at the top and
 * the one claim that has to be made in one place — that the bands deliberately do not sum.
 */
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import type { Overview } from "@/lib/api";
import { dashboard } from "@/lib/api";
import { Banner, ErrorBoundary, Loading, Metric, MetricRow, PageHeader } from "@/components";
import { GraphPanel } from "./dashboard/GraphPanel";
import { IocPanel } from "./dashboard/IocPanel";
import { RiskBands } from "./dashboard/RiskBands";

export function Dashboard() {
  const navigate = useNavigate();
  const [overview, setOverview] = useState<Overview | null>(null);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    dashboard
      .overview()
      .then(setOverview)
      .catch((e) => setFailed(e instanceof Error ? e.message : "Could not read the dataset."));
  }, []);

  // Opening a channel opens its case file. It used to hand over to the Fetch screen, which was
  // right while Investigation was unported and wrong for two reasons afterwards: reading a
  // channel again is not what clicking a row means, and `/fetch?channel=` was read by nothing
  // -- Fetch takes `launch` and `target` -- so the click landed on an empty launch form having
  // dropped the channel on the way. Reading more of it is a control on the case file now.
  const open = (channelId: number) => navigate(`/investigation?channel=${channelId}`);

  return (
    <>
      <PageHeader
        title="Dashboard"
      />

      {failed && <Banner tone="error">{failed}</Banner>}

      {!overview ? (
        <Loading label="Reading the dataset" />
      ) : (
        <div className="space-y-5">
          {/* The labelling callout is hidden with its nav entry: an invitation on the screen
              analysts open every day is the same invitation, in the place they cannot miss.
              Restore both together. */}

          <MetricRow>
            <Metric label="Channels" value={overview.channels.toLocaleString()}
                    hint={`${overview.targets_india.toLocaleString()} target an Indian audience`} />
            <Metric label="High risk" value={overview.bands.high.toLocaleString()} tone="high"
                    hint={`${overview.bands.medium.toLocaleString()} medium`} />
            <Metric label="Unassessed" value={overview.bands.unassessed.toLocaleString()}
                    tone="none"
                    hint="Could not be read, not the same as clean" />
            <Metric label="References" value={overview.references.toLocaleString()}
                    hint={`${overview.edges.toLocaleString()} distinct edges`} />
          </MetricRow>

          <RiskBands bands={overview.bands} onOpen={open} />
          <ErrorBoundary what="The network graph">
            <GraphPanel onOpen={open} />
          </ErrorBoundary>
          {/* Was a two-column grid holding the IOC panel and the backup watchlist. The
              watchlist moved into the Channels tabs, where the rows it lists are looked for. */}
          <IocPanel />
        </div>
      )}
    </>
  );
}
