/**
 * Folding newly-read image text into the channel scores that predate it.
 *
 * **A low score means "no evidence found", which is not the same as "no evidence exists".**
 * These operators post rate cards and payment QRs as images with no caption, so the classifier
 * sees an almost empty corpus and returns nearly zero. Reading the images is only half of it —
 * until this runs, the text is in the database and the verdict still says Low Risk.
 *
 * Measured on the live dataset: 42 channels checked, 3 moved, and **two of them went from
 * "Low Risk / Clean" at 0 to "High Risk (Gambling)" at 60 and 61** on their image text alone.
 * That is why the changed rows are shown rather than a count — a rescore that re-graded a
 * channel from clean to high risk is a finding somebody has to see.
 */
import { useState } from "react";
import { localOcr, type RescoredChannel } from "@/lib/api";
import { Banner, Button, Card, CardHeader, Column, Mono, RiskBadge, Table } from "@/components";

const MOVED: Column<RescoredChannel>[] = [
  { key: "channel", header: "Channel", render: (r) => <Mono>{r.channel_id}</Mono> },
  {
    key: "before",
    header: "Was",
    render: (r) => <RiskBadge risk={{ score: r.risk_before, classification: r.was }} />,
  },
  {
    key: "after",
    header: "Now",
    render: (r) => <RiskBadge risk={{ score: r.risk_after, classification: r.now }} />,
  },
];

export function OcrRescoreCard({ pending, onNotify, onChanged }: {
  /** Channels whose images were read after they were last scored. Null when unknown. */
  pending: number | null;
  onNotify: (tone: "ok" | "error", text: string) => void;
  onChanged: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ checked: number; changed: RescoredChannel[] } | null>(null);

  async function run() {
    setBusy(true);
    try {
      const r = await localOcr.rescore();
      setResult(r);
      onNotify("ok", r.changed.length
        ? `Rescored ${r.checked} channel(s); ${r.changed.length} moved.`
        : `Rescored ${r.checked} channel(s); no verdict changed.`);
      onChanged();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "The rescore failed.");
    } finally {
      setBusy(false);
    }
  }

  const waiting = pending ?? 0;

  return (
    <Card>
      <CardHeader
        title="Apply image text to channel scores"
        action={
          <Button disabled={busy || waiting === 0} onClick={run}>
            {busy ? "Rescoring…" : waiting ? `Rescore ${waiting} channel${waiting === 1 ? "" : "s"}` : "Nothing to rescore"}
          </Button>
        }
      />
      <div className="space-y-3 p-4">
        {pending === null ? (
          <Banner tone="warning">Could not check which channels are waiting to be rescored.</Banner>
        ) : waiting === 0 ? (
          <p className="text-base text-ink-muted">
            Every channel is scored with the image text read so far.
          </p>
        ) : (
          <p className="text-base text-ink-muted">
            <span className="font-semibold text-ink-body">{waiting}</span> channel(s) have image
            text that has not been scored yet, so their risk does not reflect what was read from
            their images. This costs no Telegram calls, since it re-reads stored evidence, but it
            runs in one pass, so allow a few seconds per channel.
          </p>
        )}

        {result && (
          result.changed.length === 0 ? (
            <Banner tone="notice">
              Checked {result.checked}; no verdict changed. The image text agreed with what the
              messages already said.
            </Banner>
          ) : (
            <div className="space-y-2">
              {/* States what happened, never what it means. A run that nudged one channel by
                  six points and a run that moved two from Clean to High Risk both land here,
                  and a banner asserting the second reads as a finding when it was the first. */}
              <Banner tone="warning">
                {result.changed.length} of {result.checked} channel(s) changed once their image
                text was scored. A large move means that channel was posting its evidence as
                pictures, so its old verdict was drawn from almost no text.
              </Banner>
              <Table
                rows={result.changed}
                columns={MOVED}
                rowKey={(r) => r.channel_id}
                maxHeight={280}
                empty={null}
              />
            </div>
          )
        )}
      </div>
    </Card>
  );
}
