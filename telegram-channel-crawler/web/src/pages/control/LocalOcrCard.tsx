/**
 * OCR readers on the machine serving this console.
 *
 * The pull API stays the main path — desktops elsewhere claim work over HTTP. This is the case
 * it cannot serve: **a browser may not start a process on the machine somebody is viewing from**,
 * so "run it here" can only ever mean the console's own host. Said on the card rather than left
 * for somebody to discover when their laptop does not light up.
 */
import { useCallback, useEffect, useState } from "react";
import { localOcr, type LocalOcr } from "@/lib/api";
import { Banner, Button, Card, CardHeader, LogTail, Metric, MetricRow, Mono, Slider } from "@/components";

export function LocalOcrCard({ onNotify, onChanged }: {
  onNotify: (tone: "ok" | "error", text: string) => void;
  onChanged: () => void;
}) {
  const [state, setState] = useState<LocalOcr | null>(null);
  const [wanted, setWanted] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const next = await localOcr.status();
      setState(next);
      // Only seeds the stepper; typing over it must not be undone by the next refresh.
      setWanted((w) => (w === null ? Math.max(1, next.recommended) : w));
    } catch {
      setState(null);
    }
  }, []);

  useEffect(() => {
    load();
    // The recommendation is a live reading of load average, so it goes stale while you look
    // at it. Slow: this measures the host, it does not need to be a live tail.
    const timer = window.setInterval(() => { if (!document.hidden) load(); }, 10000);
    return () => window.clearInterval(timer);
  }, [load]);

  async function act(what: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await what();
      onNotify("ok", done);
      await load();
      onChanged();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  if (!state) return null;

  const blocked = !state.tesseract || state.api_reachable === false;
  const canStart = state.max_instances > 0 && !blocked;

  return (
    <Card>
      <CardHeader
        title="Run OCR on this server"
        action={
          state.running > 0 ? (
            <Button variant="danger" disabled={busy}
                    onClick={() => act(() => localOcr.stop(), "Readers stopped.")}>
              Stop {state.running} reader{state.running === 1 ? "" : "s"}
            </Button>
          ) : (
            <Button disabled={busy || !canStart}
                    onClick={() => act(async () => {
                      const r = await localOcr.start(wanted ?? state.recommended);
                      if (r.note) onNotify("ok", r.note);
                    }, "Readers started.")}>
              Start
            </Button>
          )
        }
      />
      <div className="space-y-3 p-4">
        <MetricRow>
          <Metric label="Cores" value={String(state.cores)} />
          <Metric label="Load average" value={state.load_average.toFixed(2)} />
          <Metric label="Free memory" value={`${Math.round(state.available_ram_mb / 1024)} GB`} />
          <Metric label="Running" value={String(state.running)} />
        </MetricRow>

        {!state.tesseract && (
          <Banner tone="error">
            tesseract is not installed here, so a reader would start, fail on its first image
            and exit. Install it with <Mono>sudo apt install tesseract-ocr</Mono>.
          </Banner>
        )}
        {state.api_reachable === false && (
          <Banner tone="error">
            The OCR pull API is not answering, so a reader would start and never claim any
            work. Start it with{" "}
            <Mono>sudo systemctl start telegram-crawler-ocr-api</Mono>.
          </Banner>
        )}
        {!blocked && state.recommended === 0 && state.max_instances > 0 && (
          <Banner tone="warning">
            None recommended right now: {state.reason}. You can still start readers: the
            machine allows up to {state.max_instances}, but the crawl will have less headroom.
          </Banner>
        )}

        {state.running === 0 && canStart && (
          <div>
            <Slider
              label="Readers to start"
              min={1}
              max={Math.max(1, state.max_instances)}
              value={wanted ?? state.recommended}
              onChange={setWanted}
              hint={
                (wanted ?? state.recommended) > state.recommended
                  ? `Above the recommended ${state.recommended} (${state.reason}). It will run, but `
                    + `the crawl just has less headroom while it does.`
                  : `${state.recommended} recommended: ${state.reason}. The crawl keeps the rest.`
              }
            />
          </div>
        )}

        <p className="text-sm text-ink-faint">
          This starts readers on the machine serving the console, not on your own computer, and a
          web page cannot start a process on the machine you are viewing it from. To read images
          on another machine, register it under <span className="text-ink-muted">Register a
          desktop</span> below and run the client there.
        </p>

        {state.running > 0 && (
          <details>
            <summary className="cursor-pointer text-md text-ink-body">
              Reader log (live)
            </summary>
            <div className="mt-2">
              <LogTail src="/api/ocr/local/0/log" running />
            </div>
          </details>
        )}
      </div>
    </Card>
  );
}
