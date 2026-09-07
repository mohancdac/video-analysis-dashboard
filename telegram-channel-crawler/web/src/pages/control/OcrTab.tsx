/**
 * The OCR desktops and the queue they drain.
 *
 * **Global, not per-dataset.** A blob's OCR text does not depend on which crawl downloaded
 * it, so this is the one part of this page that is not scoped to a dataset — said out loud,
 * because every other tab is and a reader would reasonably assume this one is too.
 */
import { useEffect, useState } from "react";
import type { OcrView } from "@/lib/api";
import { control } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, EmptyState, Field, Loading, Metric, MetricRow, Mono,
  PANEL_HEIGHT, Table,
} from "@/components";

import { LocalOcrCard } from "./LocalOcrCard";
import { OcrRescoreCard } from "./OcrRescoreCard";

export function OcrTab({ onNotify }: {
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [data, setData] = useState<OcrView | null>(null);
  const [unavailable, setUnavailable] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [issued, setIssued] = useState<{ name: string; token: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    control
      .ocr()
      .then((r) => { setData(r); setUnavailable(null); })
      .catch((e) => setUnavailable(e instanceof Error ? e.message : "The OCR queue is not readable."));

  useEffect(() => { load(); }, []);

  if (unavailable) {
    return (
      <Card className="p-6">
        <EmptyState
          kind="crawl"
          title="The OCR queue is not readable"
          detail={unavailable}
          note="The media schema is created the first time a worker stores an image. On a dataset that has never downloaded media this is an ordinary state, not a fault."
        />
      </Card>
    );
  }
  if (!data) return <Loading label="Reading the OCR queue" />;

  return (
    <div className="space-y-5">
      <Banner tone="notice">
        This queue is <span className="font-semibold">global</span>: it covers every dataset,
        unlike the rest of this page. Every reader pulls from the shared queue, so adding one adds
        throughput, whether it runs on this server or on a desktop elsewhere.
      </Banner>

      <MetricRow>
        <Metric label="Waiting" value={data.queue.pending.toLocaleString()} />
        <Metric label="In progress" value={data.queue.leased.toLocaleString()} />
        <Metric label="Read" value={data.queue.done.toLocaleString()} />
        <Metric label="Failed" value={data.queue.failed.toLocaleString()}
                tone={data.queue.failed > 0 ? "high" : "plain"}
                hint="Defeated three desktops" />
      </MetricRow>

      <LocalOcrCard onNotify={onNotify} onChanged={load} />

      <OcrRescoreCard pending={data.rescore_pending} onNotify={onNotify} onChanged={load} />

      {data.queue.total === 0 && (
        <Banner tone="warning">
          No images have been downloaded yet. Media capture happens during a crawl and Telegram
          file references expire, so images cannot be fetched after the fact.
        </Banner>
      )}

      <Card className="p-4">
        <CardHeader
          title="Desktops"
          action={
            data.queue.failed > 0 ? (
              <Button
                disabled={busy}
                onClick={async () => {
                  setBusy(true);
                  try {
                    const r = await control.requeueFailedImages();
                    onNotify("ok", `Requeued ${r.requeued} image(s).`);
                    await load();
                  } catch (error) {
                    onNotify("error",
                      error instanceof Error ? error.message : "Could not requeue.");
                  } finally {
                    setBusy(false);
                  }
                }}
              >
                Requeue {data.queue.failed} failed
              </Button>
            ) : undefined
          }
        />
        <div className="mt-3">
          <Table
            columns={[
              { key: "name", header: "Desktop",
                render: (w) => <Mono className="text-ink-body">{w.name}</Mono> },
              { key: "active", header: "Active", width: "100px",
                render: (w) => (w.is_active ? "yes" : "disabled") },
              { key: "seen", header: "Last seen", width: "170px",
                render: (w) => (w.last_seen_at ?? "").slice(0, 16) || "never" },
              { key: "done", header: "Read", align: "right", width: "100px",
                render: (w) => (w.completed ?? 0).toLocaleString() },
              {
                key: "toggle", header: "", width: "110px",
                render: (w) => (
                  <Button
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await control.setOcrWorkerActive(w.worker_id, !w.is_active);
                        onNotify("ok", `${w.name} ${w.is_active ? "disabled" : "enabled"}.`);
                        await load();
                      } catch (error) {
                        onNotify("error",
                          error instanceof Error ? error.message : "That did not work.");
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    {w.is_active ? "Disable" : "Enable"}
                  </Button>
                ),
              },
            ]}
            rows={data.workers}
            rowKey={(w) => w.worker_id}
            maxHeight={PANEL_HEIGHT}
            empty={
              <EmptyState kind="crawl" title="No desktops registered"
                          detail="Nothing is draining the OCR queue. Register one below to give it a token." />
            }
          />
        </div>
      </Card>

      <Card className="p-4">
        <CardHeader title="Register a desktop" />
        <p className="pt-2 text-sm text-ink-faint">
          The token is shown <span className="text-ink-body">once</span>. It is stored hashed,
          so it cannot be shown again, so copy it now or issue another.
        </p>
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <Field label="Name" value={name} onChange={(e) => setName(e.target.value)}
                 placeholder="lab-desktop-2" className="min-w-56" />
          <Button
            disabled={busy || !name.trim()}
            onClick={async () => {
              setBusy(true);
              try {
                const r = await control.addOcrWorker(name.trim());
                setIssued(r);
                setName("");
                await load();
              } catch (error) {
                onNotify("error", error instanceof Error ? error.message : "Could not register.");
              } finally {
                setBusy(false);
              }
            }}
          >
            Register
          </Button>
        </div>
        {issued && (
          <Banner tone="notice">
            <div className="font-semibold">Token for {issued.name}, copy it now</div>
            <Mono className="mt-1 block break-all text-ink-head">{issued.token}</Mono>
          </Banner>
        )}
      </Card>
    </div>
  );
}
