/**
 * Read more of the channel already on screen, without leaving the case file.
 *
 * **Collapsed until asked for, deliberately.** The launch controls used to sit above this
 * page and were taken off it, because the first thing on a case file was a dozen inputs
 * rather than the channel somebody came to read. That reason still holds. What was wrong was
 * removing the action entirely: an analyst who has just read the messages and found the
 * history thin had to copy the handle to another screen to ask for more of it.
 *
 * **The form is `LaunchForm`, not a copy of it.** The fetch window is a vocabulary with real
 * consequences -- a search term or one media type makes the read unrepresentative and stops
 * it re-scoring the channel, and skipping attachments is 58x faster -- so a second, simpler
 * form here would be a second definition of what a fetch is, and the one that goes stale.
 * The only difference is that the target is fixed: the case file IS the target.
 *
 * The roster and the fetch options are read when the panel is opened, not when the page
 * loads. Two requests on every case file, for a panel most readers never open, is a cost
 * paid by everybody for a few.
 */
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import type { ChannelDetail, Crawler, FetchOptions } from "@/lib/api";
import { crawl } from "@/lib/api";
import { Banner, Button, Card, Loading } from "@/components";
import { LaunchForm } from "../fetch/LaunchForm";

/**
 * What to hand the launcher as the target.
 *
 * The handle when there is one, because that is what a person recognises in the queue and in
 * the audit row. The numeric id otherwise: `parse_target` reads a bare number as the channel
 * itself, so a private channel with no public handle still resolves, and it resolves without
 * spending the invite check that is the most rate-limited call Telegram offers.
 */
function targetFor(channel: ChannelDetail): string {
  return channel.username ? `@${channel.username}` : String(channel.channel_id);
}

export function FetchMore({ channel, onNotify }: {
  channel: ChannelDetail;
  onNotify: (tone: "ok" | "error", message: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [options, setOptions] = useState<FetchOptions | null>(null);
  const [fleet, setFleet] = useState<Crawler[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const [launched, setLaunched] = useState<string | null>(null);

  useEffect(() => {
    if (!open || options) return;
    let live = true;
    Promise.all([crawl.options(), crawl.crawlers()])
      .then(([o, f]) => {
        if (!live) return;
        setOptions(o);
        setFleet(f.crawlers);
        setFailed(null);
      })
      .catch((error) => {
        if (!live) return;
        setFailed(error instanceof Error ? error.message : "Could not read the crawlers.");
      });
    return () => { live = false; };
  }, [open, options]);

  // A different channel is a different job. Leaving the last launch on screen would offer a
  // link that follows work on a channel nobody is looking at any more.
  useEffect(() => {
    setLaunched(null);
  }, [channel.channel_id]);

  if (!open) {
    return (
      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <h2 className="text-lg font-semibold text-ink-head">Read more of this channel</h2>
            <p className="mt-0.5 text-sm text-ink-faint">
              {channel.last_crawled
                ? "Queue another pass over its history, on your terms: how many messages, "
                  + "which direction, a date range, a search term, with or without attachments."
                : "Nothing has been read from this channel yet. Queue a first pass over its "
                  + "history."}
            </p>
          </div>
          <Button variant="primary" className="ml-auto" onClick={() => setOpen(true)}>
            Fetch messages
          </Button>
        </div>
      </Card>
    );
  }

  return (
    <div className="space-y-3">
      {failed && <Banner tone="error">{failed}</Banner>}

      {launched && (
        <Banner tone="notice">
          Queued. It runs on a crawler when one is free.{" "}
          <Link className="underline" to={`/fetch?launch=${encodeURIComponent(launched)}`}>
            Follow it on the Fetch screen
          </Link>
          , where its progress and its controls are.
        </Banner>
      )}

      {!options || !fleet ? (
        failed ? (
          <Card className="p-4">
            <Button onClick={() => setOpen(false)}>Close</Button>
          </Card>
        ) : (
          <Card><Loading label="Reading the crawlers" /></Card>
        )
      ) : (
        <>
          <LaunchForm
            options={options}
            fleet={fleet}
            lockedTarget={targetFor(channel)}
            title={`Read more of ${channel.username ? `@${channel.username}` : channel.title}`}
            submitLabel={channel.last_crawled ? "Read more of this channel" : "Read this channel"}
            onLaunched={(launchId, message) => {
              setLaunched(launchId);
              onNotify("ok", message);
            }}
            onError={(message) => onNotify("error", message)}
          />
          <div className="flex justify-end">
            <Button onClick={() => setOpen(false)}>Close this panel</Button>
          </div>
        </>
      )}
    </div>
  );
}
