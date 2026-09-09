import { useCallback, useEffect, useRef, useState } from "react";
import { api, type WorkerLog } from "@/lib/api";
import { ScrollArea } from "./ScrollArea";

/**
 * A worker's log, followed while it runs.
 *
 * Polls rather than streams. An analyst leaves this page open for hours, and a stream would
 * hold one connection per open panel per viewer for all of it; a poll that asks only for what
 * has arrived since the last offset costs the new output instead, survives a laptop sleeping,
 * and needs nothing added to the nginx in front of it.
 *
 * Three things this has to get right, none of them about fetching:
 *
 * - **Stop when nobody is looking.** Polling continues in a hidden tab otherwise, so seven
 *   analysts who left the console open overnight are seven requests a second against a box
 *   whose whole job is the crawl.
 * - **Stop following when the reader scrolls up.** Snapping back to the bottom on every poll
 *   makes it impossible to read the line you just stopped on.
 * - **Bound the buffer.** A worker printing all night would otherwise grow this array until
 *   the tab dies.
 */

/** Fast enough to read as live, slow enough that an idle panel is not a busy loop. */
const POLL_MS = 2000;
/** Lines kept in the browser. Roughly an hour of a busy worker. */
const MAX_LINES = 2000;
/** How close to the bottom still counts as "following". Allows for a partial line. */
const STICK_PX = 40;

export function LogTail({ src, running, missingNote }: {
  /** Path to poll. It must answer `{lines, offset, rotated, skipped, missing}`. */
  src: string;
  running: boolean;
  /**
   * What "there is nothing to read" means for this source.
   *
   * A worker log and a systemd unit are absent for different reasons, and "this worker has
   * never run" is a wrong sentence in front of a journal that simply has no entries yet.
   */
  missingNote?: string;
}) {
  const [lines, setLines] = useState<string[]>([]);
  const [note, setNote] = useState("");
  const [failed, setFailed] = useState("");
  // A byte position for a file, an opaque cursor for a journal unit. Held and echoed, never
  // read: one panel follows either kind because it does not care which it has.
  const offset = useRef<number | string | undefined>(undefined);
  const box = useRef<HTMLDivElement | null>(null);
  const following = useRef(true);

  const poll = useCallback(async () => {
    try {
      const batch: WorkerLog = await api.get<WorkerLog>(
        // Omitted, not sent empty: `offset=` is an empty string to FastAPI and fails int
        // parsing, so a client that always appends it gets a 422 on its very first poll.
        offset.current === undefined
          ? src
          // Encoded: a journal cursor carries `=` and `;`, which are query syntax unescaped.
          : `${src}?offset=${encodeURIComponent(String(offset.current))}`);
      offset.current = batch.offset;
      setFailed("");
      if (batch.missing) {
        setNote(missingNote
          ?? "This worker has never run on this machine, so there is no log for it.");
        return;
      }
      // Both are gaps in what the reader is seeing, and saying nothing would let the log look
      // continuous when it is not.
      if (batch.rotated) setNote("The worker restarted. Everything above this is a previous run.");
      else if (batch.skipped) setNote("The worker output more than one refresh can carry; a gap was skipped.");
      if (batch.lines.length) {
        setLines((old) => [...old, ...batch.lines].slice(-MAX_LINES));
      }
    } catch (error) {
      // Kept polling rather than torn down: the API restarting, or a laptop waking up, is the
      // ordinary case, and a panel that gives up on the first failure has to be reopened by hand.
      setFailed(error instanceof Error ? error.message : "Could not read the log.");
    }
  }, [src, missingNote]);

  useEffect(() => {
    let timer: number | undefined;
    let stopped = false;

    const tick = async () => {
      if (stopped) return;
      if (!document.hidden) await poll();
      if (!stopped) timer = window.setTimeout(tick, POLL_MS);
    };
    tick();

    // A tab coming back to the foreground catches up at once rather than after a full interval.
    const onVisible = () => { if (!document.hidden) poll(); };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      stopped = true;
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [poll]);

  useEffect(() => {
    const el = box.current;
    if (el && following.current) el.scrollTop = el.scrollHeight;
  }, [lines]);

  function onScroll() {
    const el = box.current;
    if (!el) return;
    following.current = el.scrollHeight - el.scrollTop - el.clientHeight < STICK_PX;
  }

  return (
    <div>
      <div className="mb-1.5 flex items-center gap-2 text-sm text-ink-faint">
        <span
          className={`inline-block h-1.5 w-1.5 rounded-full ${
            running ? "bg-live-text" : "bg-ink-faint"
          }`}
          aria-hidden
        />
        {running ? "Following, refreshed every 2s" : "Worker stopped, showing the last output"}
        {lines.length ? <span>· {lines.length} lines</span> : null}
      </div>
      {failed ? <div className="mb-1.5 text-sm text-risk-high-text">{failed}</div> : null}
      {note ? <div className="mb-1.5 text-sm text-risk-med-text">{note}</div> : null}
      <ScrollArea
        height={280}
        className="rounded border border-surface-line bg-surface-page p-2"
        ref={box}
        onScroll={onScroll}
      >
        <pre className="whitespace-pre-wrap font-mono text-xs text-ink-muted">
          {lines.length ? lines.join("\n") : "Waiting for output…"}
        </pre>
      </ScrollArea>
    </div>
  );
}
