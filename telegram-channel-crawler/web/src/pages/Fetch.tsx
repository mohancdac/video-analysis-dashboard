/**
 * Fetch — read a channel from Telegram, and see what the crawlers are already doing.
 *
 * The queue comes before the form on purpose: a pin is exclusive, so a task named for a busy
 * account waits behind that account however idle the rest are. Reading the queue first is what
 * makes choosing a crawler a decision rather than a guess.
 */
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { Crawler, FetchOptions, PressureRow, UnfinishedLaunch, WaitingTask } from "@/lib/api";
import { crawl } from "@/lib/api";
import { Banner, Button, Card, CardHeader, Loading, PageHeader, ToastStack } from "@/components";
import { useToasts } from "@/lib/useToasts";
import { LaunchForm } from "./fetch/LaunchForm";
import { LaunchProgress } from "./fetch/LaunchProgress";
import { QueuePressure } from "./fetch/QueuePressure";
import { WaitingQueue } from "./fetch/WaitingQueue";

export function Fetch() {
  const [params, setParams] = useSearchParams();
  const { messages, push, dismiss } = useToasts();

  const [options, setOptions] = useState<FetchOptions | null>(null);
  const [crawlers, setCrawlers] = useState<Crawler[]>([]);
  const [pinned, setPinned] = useState<PressureRow[]>([]);
  const [pool, setPool] = useState<PressureRow | null>(null);
  const [tasks, setTasks] = useState<WaitingTask[]>([]);
  const [counts, setCounts] = useState({ waiting: 0, running: 0 });
  const [unfinished, setUnfinished] = useState<UnfinishedLaunch[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState<string | null>(null);

  // The launch id lives in the URL, so a reload keeps watching the job rather than losing it
  // while it runs on unwatched. That is the worst way this screen can fail: the work carries
  // on, the queue knows all about it, and the person who started it is told nothing.
  const following = params.get("launch");
  // Handed over from Investigation, which has no launch panel of its own: that screen holds
  // what was already read, and reading more of it is this screen's job.
  const handedOver = params.get("target") ?? "";

  const reload = useCallback(async () => {
    try {
      const [pressure, waiting, fleet, mine] = await Promise.all([
        crawl.pressure(),
        crawl.waiting(),
        crawl.crawlers(),
        crawl.unfinished(),
      ]);
      setPinned(pressure.pinned);
      setPool(pressure.pool);
      setTasks(waiting.tasks);
      setCounts({ waiting: waiting.waiting, running: waiting.running });
      setCrawlers(fleet.crawlers);
      setUnfinished(mine.launches);
      setFailed(null);
    } catch (error) {
      setFailed(error instanceof Error ? error.message : "Could not read the queue.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    crawl.options().then(setOptions).catch(() => setOptions(null));
    reload();
  }, [reload]);

  function follow(launchId: string, message: string) {
    setParams({ launch: launchId });
    push("ok", message);
    reload();
  }

  function changed(message: string) {
    push("ok", message);
    reload();
  }

  return (
    <>
      <PageHeader
        title="Fetch a channel"
        subtitle="Read a channel from Telegram into this dataset. Anything already collected is on the Investigation page, thats how the new messages get there."
      />

      {failed && <Banner tone="error">{failed}</Banner>}

      <div className="space-y-5">
        <QueuePressure pinned={pinned} pool={pool} loading={loading} />

        {options ? (
          <LaunchForm
            options={options}
            fleet={crawlers}
            onLaunched={follow}
            onError={(message) => push("error", message)}
            initialTarget={handedOver}
          />
        ) : (
          <Card><Loading label="Reading the fetch options" /></Card>
        )}

        {following ? (
          <LaunchProgress
            launchId={following}
            options={options ?? EMPTY_OPTIONS}
            onClear={() => {
              setParams({});
              reload();
            }}
            onStopped={changed}
          />
        ) : (
          unfinished.length > 0 && (
            <Card>
              <CardHeader title="Still running from an earlier visit" />
              <div className="space-y-2 px-4 py-3">
                {unfinished.map((launch) => (
                  <div key={launch.launch_id} className="flex flex-wrap items-center gap-3">
                    <span className="text-md text-ink-body">{launch.target}</span>
                    <span className="text-sm text-ink-faint">{launch.window}</span>
                    <Button
                      variant="link"
                      onClick={() => setParams({ launch: launch.launch_id })}
                    >
                      Follow
                    </Button>
                  </div>
                ))}
              </div>
            </Card>
          )
        )}

        <WaitingQueue
          tasks={tasks}
          waiting={counts.waiting}
          running={counts.running}
          crawlers={crawlers}
          loading={loading}
          onChanged={changed}
        />
      </div>

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}

/** Until the vocabularies arrive. The rail draws nothing rather than a list invented here. */
const EMPTY_OPTIONS: FetchOptions = {
  media: [], content: [], search_max: 120, max_messages: 3000,
  max_message_id: 2147483647, presets: [], stages: [],
};
