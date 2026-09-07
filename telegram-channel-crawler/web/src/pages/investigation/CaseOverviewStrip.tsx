/**
 * The case file at a glance: members, stored posts, websites, live websites, attachments and
 * scored signals.
 *
 * Every figure comes from the server already computed. Two of them are not counts of rows and
 * that is why: "websites" excludes mainstream platforms and team-suppressed domains, because
 * "this channel promotes 66 websites" must not be ten links to YouTube; and "live" counts
 * probe verdicts, so an unprobed domain is never rendered as a dead one.
 *
 * It fails quietly. These are a convenience above the tabs, and a case file must still open
 * when one count cannot be read.
 */
import { useEffect, useState } from "react";
import type { CaseOverview } from "@/lib/api";
import { investigation } from "@/lib/api";
import { Metric, MetricRow } from "@/components";

export function CaseOverviewStrip({ channelId }: { channelId: number }) {
  const [data, setData] = useState<CaseOverview | null>(null);

  useEffect(() => {
    setData(null);
    investigation.overview(channelId).then(setData).catch(() => setData(null));
  }, [channelId]);

  if (!data) return null;

  const hidden = data.websites_hidden;
  // "6 live" against nine probed and against sixty-six domains are different claims. Nobody
  // has looked at most of these, and silence is not a clean bill of health.
  const live = data.websites_checked === 0
    ? "—"
    : `${data.websites_live}/${data.websites_checked}`;

  return (
    <MetricRow>
      <Metric label="Members"
              value={data.members === null ? "—" : data.members.toLocaleString()} />
      <Metric label="Messages stored" value={data.messages_stored.toLocaleString()} />
      <Metric label="Websites" value={data.websites.toLocaleString()}
              hint={hidden > 0 ? `${hidden} mainstream or suppressed not counted` : undefined} />
      <Metric label="Websites live" value={live}
              hint={data.websites_checked === 0
                ? "none probed yet, which is not the same as none live"
                : `of ${data.websites_checked} probed`} />
      <Metric label="File attachments" value={data.attachments.toLocaleString()}
              hint={`documents and APKs, in the last ${data.media_window} posts`} />
      <Metric label="Signals scored" value={data.signals_scored.toLocaleString()} />
    </MetricRow>
  );
}
