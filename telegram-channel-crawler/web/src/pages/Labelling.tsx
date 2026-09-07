/**
 * The labelling screen: build the study's gold set, one channel at a time.
 *
 * Temporary and self-contained. It reads channels and writes to the `research` schema, which
 * nothing in the crawl reads — so a thousand judgements made here cannot change what gets
 * crawled. That separation is deliberate: the obvious place for a human verdict is
 * `manual_classifier_result`, and that column gates frontier expansion.
 *
 * **The card opens on the five most recent posts and grows only when the reader asks.** What
 * the study measures is not the verdict but where the reader stopped: a `yes` has a natural
 * stopping point — the first conclusive post — and a `no` has none, because absence cannot be
 * proved, only run out of. That asymmetry is the whole reason the crawler's message cap
 * matters: it never costs a fast yes, it only ever costs a slow one.
 *
 * Every analyst judges every channel in the cohort, independently, in one shared order.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError, labelling, type LabelCard, type LabelProgress,
} from "@/lib/api";
import {
  Banner, Button, Card, EmptyState, Loading, PageHeader, ProgressBar,
} from "@/components";
import { ChannelFacts } from "./labelling/ChannelFacts";
import { Criterion } from "./labelling/Criterion";
import { RevealBar } from "./labelling/RevealBar";
import { PostList } from "./labelling/PostList";

/** The three answers, their keys, and the word on the button. */
const VERDICTS = [
  { verdict: "yes", key: "y", label: "Yes, money gaming", variant: "primary" as const },
  { verdict: "no", key: "n", label: "No", variant: "secondary" as const },
  { verdict: "unsure", key: "c", label: "Can't tell", variant: "secondary" as const },
];

export function Labelling() {
  const [card, setCard] = useState<LabelCard | null>(null);
  const [progress, setProgress] = useState<LabelProgress | null>(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(true);
  // Review walks the labeller's own past verdicts forwards through the cohort. The cursor is
  // a position rather than an index into a list: the set being walked is the caller's own
  // labels, which they are editing as they go.
  const [reviewing, setReviewing] = useState(false);
  const cursor = useRef(-1);
  const [error, setError] = useState<string | null>(null);

  // When the current card was shown. Reported with the verdict so the paper can say how long
  // these judgements actually took, rather than assert that every one had the same care.
  const shownAt = useRef<number>(Date.now());
  // Words actually on screen. Counted here rather than server-side because it must match what
  // the reader saw, not what the budget asked for — they differ whenever a channel ran out.
  const words = card ? card.posts.reduce((n, p) => n + (p.text ? p.text.split(/\s+/).filter(Boolean).length : 0), 0) : 0;
  // Guards the keyboard: a held key would otherwise fire a verdict per repeat and race
  // through several channels before the first response lands.
  const sending = useRef(false);

  const load = useCallback(async (mode = reviewing) => {
    setBusy(true);
    setError(null);
    try {
      const [next, p] = await Promise.all([
        mode ? labelling.review(cursor.current) : labelling.next(),
        labelling.progress(),
      ]);
      if (mode && next.card) cursor.current = next.card.position;
      setProgress(p);
      setDone(next.done);
      setCard(next.card);
      shownAt.current = Date.now();
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not load the next channel.");
    } finally {
      setBusy(false);
      sending.current = false;
    }
  }, [reviewing]);

  useEffect(() => { void load(); }, [load]);

  // Stepping up fetches more of the SAME channel. Re-running `load` would hand back whatever
  // is at the head of the queue and silently swap the channel under the reader.
  const reveal = useCallback(async (to?: number) => {
    const target = to ?? card?.next_rung ?? null;
    if (!card || target === null || sending.current) return;
    setBusy(true);
    try {
      const got = await labelling.posts(card.channel_id, target);
      setCard(got.card);
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Could not load more messages.");
    } finally {
      setBusy(false);
    }
  }, [card]);

  function startReview() {
    cursor.current = -1;
    setReviewing(true);
  }

  function stopReview() {
    cursor.current = -1;
    setReviewing(false);
  }

  const judge = useCallback(async (verdict: string) => {
    if (sending.current || !card) return;
    sending.current = true;
    const seconds = (Date.now() - shownAt.current) / 1000;
    try {
      await labelling.record(card.channel_id, verdict, seconds, {
        rung: card.rung ?? 0,
        messages_seen: card.posts.length,
        words_seen: words,
      });
      await load();
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "The verdict was not saved.");
      sending.current = false;
    }
  }, [card, load, words]);

  const undo = useCallback(async () => {
    if (sending.current) return;
    sending.current = true;
    try {
      await labelling.undo();
      await load();
    } catch (exc) {
      setError(exc instanceof ApiError ? exc.message : "Nothing was undone.");
      sending.current = false;
    }
  }, [load]);

  // The keyboard is the whole point at 1,000 channels: it is the difference between two hours
  // and four. `repeat` is refused so a held key cannot run away through the queue.
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (event.repeat || event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.key.toLowerCase() === "m") { event.preventDefault(); void reveal(); return; }
      const hit = VERDICTS.find((v) => v.key === event.key.toLowerCase());
      if (hit) { event.preventDefault(); void judge(hit.verdict); return; }
      if (event.key.toLowerCase() === "u" && !reviewing) {
        event.preventDefault();
        void undo();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [judge, undo, reviewing]);

  const mine = progress?.mine ?? 0;
  // This labeller's own share, once the work has been divided. Falling back to the whole
  // reachable cohort matters: before assignment everybody's queue IS the cohort, and showing
  // 0 there would read as "you have nothing to do".
  //
  // The 235 channels whose DEEP fetch was withdrawn still count — they keep everything
  // collected before and are perfectly judgeable, they simply cannot reach the top rungs,
  // which `messages_seen` records per judgement rather than hiding here.
  const cohort = progress?.assigned || progress?.reachable || progress?.cohort || 0;
  const stopping = progress?.stopping ?? [];
  // The cohort was divided and none of it came here. Distinct from "not divided yet", where
  // the whole cohort is everybody's, and from "finished", where the queue is empty because
  // the work is done. All three empty the queue; only the server can tell them apart.
  const unassigned = Boolean(progress?.divided) && (progress?.assigned ?? 0) === 0;

  return (
    <div className="flex flex-col gap-3">
      <PageHeader
        title="Labelling study"
        subtitle={
          <>
            Judging channels for the evidence-budget study. The first {progress?.core ?? 150}{" "}
            channels are judged by everyone, so the study can report how often two trained
            readers disagree; the rest are yours alone. Answers save under your own name.
            Nothing here changes the crawl: verdicts go to the study's own schema, which no
            crawl query reads.
          </>
        }
      />

      {cohort === 0 && !busy && (
        <Banner tone="notice">
          The cohort has not been drawn yet. An administrator draws it once, and it is fixed
          from then on. A sample that moves is not a sample.
        </Banner>
      )}

      {error && <Banner tone="error">{error}</Banner>}

      <Card>
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-[16rem] flex-1">
            <ProgressBar
              fraction={cohort ? mine / cohort : null}
              label={`You have judged ${mine.toLocaleString()} of ${cohort.toLocaleString()}`}
            />
            <div className="mt-1.5 flex flex-wrap gap-x-4 text-base text-ink-muted">
              <span>{(progress?.labelled ?? 0).toLocaleString()} channels judged by someone</span>
              {/* Against the channels two or more people have judged, never against the
                  cohort. "12 of 40 double-judged" and "12 of 1,000" are different findings,
                  and the second reads as agreement when it is mostly absence of a second
                  opinion. Reported live: a systematic disagreement found at row 20 is a
                  conversation about the criteria, and found at row 500 it is 500 to redo. */}
              <span>
                {progress?.disagreements ?? 0} disagreements over{" "}
                {(progress?.comparable ?? 0).toLocaleString()} channels judged by two or more
              </span>
              {/* The headline number, live. A `yes` median and a `no` median are different
                  claims and are never pooled: one is where evidence appeared, the other is
                  where the reading gave up. */}
              {stopping.map((s) => (
                <span key={s.verdict}>
                  {s.verdict}: stopped at {s.median === null ? "—" : Math.round(s.median)} msgs
                  (median of {s.n})
                </span>
              ))}
            </div>
          </div>
        </div>
      </Card>

      {busy && !card && <Loading label="Loading the next channel" />}

      {done && (
        <EmptyState
          kind="query"
          title={reviewing
            ? "You have been through all of your verdicts"
            : unassigned
              ? "You have not been given any channels yet"
              : "You have judged everything assigned to you"}
          /* "Nothing assigned" and "all done" both empty the queue and mean opposite things.
             Reported apart because the first is somebody waiting on an administrator and the
             second is somebody finished, and one message for both sends the wrong person
             away. */
          detail={reviewing
            ? "That is the end of your own labels. Press 'Back to unjudged' to leave review."
            : unassigned
              ? "An administrator divides the cohort between the labellers. Until your share is assigned there is nothing here for you to judge."
              : `All ${cohort.toLocaleString()} of your channels are judged. Your colleagues hold their own shares, so their progress is separate from yours.`}
        />
      )}

      {card && (
        <Card>
          <div className="flex flex-col gap-3">
            <Criterion progress={progress} />
            <ChannelFacts card={card} />
            <PostList posts={card.posts} total={card.counts.messages} />
            {!reviewing && card.rung !== null && (
              <RevealBar card={card} shown={card.posts.length} busy={busy}
                         onReveal={(r) => void reveal(r)} />
            )}

            <div className="flex flex-wrap items-center gap-2 border-t border-surface-line pt-3">
              {VERDICTS.map((v) => (
                <Button key={v.verdict} variant={v.variant} disabled={busy}
                        onClick={() => void judge(v.verdict)}>
                  {v.label} <span className="text-ink-faint">({v.key})</span>
                </Button>
              ))}
              {/* Hidden while reviewing: undo removes the most recently DECIDED label, which
                  in review is the one just corrected — so the control that looks like "put
                  that back" would instead delete the correction and leave the channel
                  unjudged. */}
              {!reviewing && (
                <Button variant="link" disabled={busy} onClick={() => void undo()}>
                  Undo the last one (u)
                </Button>
              )}
              <Button variant="link" disabled={busy}
                      onClick={() => (reviewing ? stopReview() : startReview())}>
                {reviewing ? "Back to unjudged" : "Review what I judged"}
              </Button>
              <span className="ml-auto text-xs text-ink-faint">
                {card.previous && (
                  <span className="mr-3 text-ink-muted">
                    you said &ldquo;{card.previous}&rdquo;
                  </span>
                )}
                position {card.position + 1} of {cohort.toLocaleString()}
              </span>
            </div>

            {/* Said on the page, not only in the paper. A labeller who forces a yes or a no on
                a channel with nothing to read is manufacturing the noise the study would then
                measure itself against. */}
            <div className="text-xs text-ink-faint">
              Answer as soon as you are sure. The point is to record how far you had to read.
              Ruling a channel out needs at least {progress?.min_rung_for_no ?? 25} messages,
              because absence cannot be shown from five. "Can't tell" is a real answer, and how
              often it is needed is a result in its own right.
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}
