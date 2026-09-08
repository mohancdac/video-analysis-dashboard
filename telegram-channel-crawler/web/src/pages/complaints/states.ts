/**
 * How a complaint's channels and its deliveries are named on screen.
 *
 * Two vocabularies, deliberately kept apart. **A target's state is what the crawl has done
 * with it; a delivery is what we have told their tool.** They answer different questions and a
 * row can be `ready` and `dead` at once -- the report exists and their copy never arrived,
 * which is precisely the case this page exists to make visible.
 *
 * The words themselves come from `domain/policy/complaints.py`. Nothing here decides a state.
 */
import type { PillTone } from "@/components";

/** In the order the crawl moves through them, which is the order the queue is read in. */
export const STATE_ORDER = [
  "queued", "resolving", "crawling", "ready",
  "failed", "unreachable", "not_a_channel", "rejected",
];

export const STATE_LABEL: Record<string, string> = {
  queued: "Waiting",
  resolving: "Resolving",
  crawling: "Reading",
  ready: "Ready",
  failed: "Failed",
  unreachable: "Unreachable",
  not_a_channel: "Not a channel",
  rejected: "Unreadable",
};

/**
 * `quiet` for anything still moving, `done` only for a channel that has actually been read.
 *
 * `unreachable` and `not_a_channel` are `stalled` rather than `quiet`: they are outcomes
 * somebody may need to act on, not a job ticking over.
 */
export const STATE_TONE: Record<string, PillTone> = {
  queued: "waiting",
  resolving: "running",
  crawling: "running",
  ready: "done",
  failed: "stalled",
  unreachable: "stalled",
  not_a_channel: "quiet",
  rejected: "quiet",
};

/** Bar segments, in `STATE_ORDER`. Tokens only; no colour is decided here. */
export const STATE_FILL: Record<string, string> = {
  queued: "bg-risk-med-line",
  resolving: "bg-accent",
  crawling: "bg-accent",
  ready: "bg-live-line",
  failed: "bg-risk-high-line",
  unreachable: "bg-risk-high-line",
  not_a_channel: "bg-surface-line",
  rejected: "bg-surface-line",
};

export const DELIVERY_LABEL: Record<string, string> = {
  not_sent: "Not sent",
  delivered: "Delivered",
  retrying: "Retrying",
  dead: "Gave up",
};

/**
 * `dead` is loud on purpose.
 *
 * With polling, a delivery that never happened is invisible and harmless, because their tool
 * asks again. With push it is a result that exists here and nowhere else, so it is the one
 * thing on this page that has to catch an eye.
 */
export const DELIVERY_TONE: Record<string, PillTone> = {
  not_sent: "quiet",
  delivered: "done",
  retrying: "waiting",
  dead: "stalled",
};

/** Counts as bar segments, in a fixed order so two complaints can be compared by shape. */
export function segmentsFor(counts: Record<string, number>) {
  return STATE_ORDER.filter((state) => (counts[state] ?? 0) > 0).map((state) => ({
    label: STATE_LABEL[state] ?? state,
    value: counts[state] ?? 0,
    className: STATE_FILL[state] ?? "bg-surface-line",
  }));
}


/**
 * States a retry is offered for: the crawl is finished with the target and did not get there.
 *
 * Not `queued`/`resolving`/`crawling` -- a second request for something already moving spends
 * a resolve confirming what is already known, out of the budget that caps the whole crawl.
 * Not `ready` either: reading more of a channel already read is the case file's job, where the
 * whole fetch window is offered rather than a bare button.
 */
export const RETRYABLE = ["unreachable", "failed", "not_a_channel", "rejected"];
