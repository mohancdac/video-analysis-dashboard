/**
 * The verdict, and the controls that change it.
 *
 * Shows the EFFECTIVE risk — an analyst's override where there is one, the classifier's
 * otherwise — and when they disagree it shows both. "The model said 12, we say 85" is the
 * finding; one number alone makes the override unreviewable.
 */
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { ChannelDetail } from "@/lib/api";
import { investigation } from "@/lib/api";
import {
  Banner, Button, Card, Field, LivenessPill, Mono, RiskBadge, Select,
} from "@/components";

const CLASSIFICATIONS = [
  "High Risk (Gambling)",
  "Medium Risk",
  "Low Risk / Clean",
  "Crypto (non-gambling)",
];

/** The API refuses a shorter one. Stated before typing, not after failing. */
const MIN_REASON = 10;

export function VerdictHeader({ channel, onChanged, onNotify }: {
  channel: ChannelDetail;
  onChanged: () => void;
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [classification, setClassification] = useState(CLASSIFICATIONS[0]!);
  const [score, setScore] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();

  const manual = channel.risk_source === "analyst";

  // What the Fetch screen can identify this channel by. A numeric id is last: it only works
  // for a channel an account has already resolved, and the handle or the invite works for one
  // nobody has touched.
  const target = channel.username ? `@${channel.username}`
               : channel.tme_link ? channel.tme_link
               : String(channel.channel_id);

  async function act(what: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await what();
      onNotify("ok", done);
      setOpen(false);
      setReason("");
      onChanged();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-xl font-semibold text-ink-head">
              {channel.title || "Untitled channel"}
            </h2>
            <LivenessPill
              status={{
                state: channel.status_state ?? null,
                checked_at: channel.status_checked_at,
                checked_by: channel.status_checked_by,
              }}
            />
          </div>
          <div className="mt-1 text-base text-ink-faint">
            {channel.username ? (
              <Mono>@{channel.username}</Mono>
            ) : channel.tme_link ? (
              <span>private · invite link</span>
            ) : (
              <span>private · no invite link captured</span>
            )}
            {" · "}
            <Mono>{channel.channel_id}</Mono>
            {channel.tme_link && (
              <>
                {" · "}
                <a href={channel.tme_link} target="_blank" rel="noreferrer"
                   className="text-accent-link hover:text-ink-head">open in Telegram</a>
              </>
            )}
          </div>
        </div>

        <div className="flex flex-col items-end gap-2">
          <RiskBadge
            risk={{
              score: channel.risk_score,
              classification: channel.classifier_result,
              source: channel.risk_source,
              set_by: channel.risk_set_by,
              classifier_score: channel.classifier_score,
              classifier_classification: channel.classifier_classification,
            }}
          />
          <div className="flex flex-wrap gap-2">
            <Button onClick={() => setOpen(!open)}>
              {manual ? "Change verdict" : "Overrule the classifier"}
            </Button>
            {manual && (
              <Button
                variant="danger"
                disabled={busy}
                onClick={() =>
                  act(() => investigation.clearRisk(channel.channel_id),
                      "Override cleared. The classifier's own verdict applies again.")
                }
              >
                Clear override
              </Button>
            )}
            <Button
              disabled={busy}
              onClick={() =>
                act(() => investigation.rescore(channel.channel_id),
                    "Re-scored from the stored messages.")
              }
            >
              Re-scan stored messages
            </Button>
            <Button
              disabled={busy}
              onClick={() =>
                act(() => investigation.recheck(channel.channel_id),
                    "Queued a liveness check. The answer arrives when a worker gets to it.")
              }
            >
              Is it still up?
            </Button>
            {/* Not a fetch: the Fetch screen opens with this channel filled in, and the
                window -- how deep, which direction, dates, a search term, which crawler --
                is still chosen there. Reading a channel spends a resolve budget that is
                capped per account, so it is never something a button here just does. */}
            <Button
              variant="primary"
              disabled={busy}
              onClick={() => navigate(`/fetch?target=${encodeURIComponent(target)}`)}
            >
              Read it again
            </Button>
          </div>
        </div>
      </div>

      {channel.restricted && (
        <Banner tone="error">
          <span className="font-semibold">Already restricted by Telegram.</span>{" "}
          {channel.restriction_reason && <>Telegram's words: “{channel.restriction_reason}”. </>}
          A restricted channel serves an empty history to blocked accounts, so any low score
          below reflects what could be read, not what it posted.
        </Banner>
      )}

      {open && (
        <div className="mt-4 space-y-3 rounded border border-surface-line bg-surface-page p-3">
          <p className="text-sm text-ink-faint">
            This does not overwrite the classifier: both are kept and every reader resolves
            them. It steers the crawl: the frontier expands from a channel's classification,
            so escalating one makes every channel it references crawlable.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Select
              label="Classification"
              value={classification}
              onChange={(e) => setClassification(e.target.value)}
              options={CLASSIFICATIONS.map((c) => ({ value: c, label: c }))}
            />
            <Field
              label="Score (optional)"
              type="number"
              min={0}
              max={100}
              value={score}
              onChange={(e) => setScore(e.target.value)}
              hint="Left blank, the class's own mid-band score is used, and a judgement should not be dressed up as a measurement."
            />
          </div>
          <Field
            label="Why"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            placeholder="What you read that the classifier missed"
            hint={`Stored with the change and shown to whoever reads it next. At least ${MIN_REASON} characters.`}
            error={
              reason.length > 0 && reason.trim().length < MIN_REASON
                ? `${MIN_REASON - reason.trim().length} more characters needed.`
                : undefined
            }
          />
          <Button
            variant="primary"
            disabled={busy || reason.trim().length < MIN_REASON}
            onClick={() =>
              act(
                () =>
                  investigation.setRisk(
                    channel.channel_id,
                    classification,
                    score === "" ? null : Number(score),
                    reason.trim(),
                  ),
                "Verdict recorded against your name.",
              )
            }
          >
            Record this verdict
          </Button>
        </div>
      )}
    </Card>
  );
}
