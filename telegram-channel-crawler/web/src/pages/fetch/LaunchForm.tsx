/**
 * The launch panel: read one named channel, on your terms.
 *
 * Three things it has to get right — an account that cannot take the work is offered and
 * labelled, the plan is stated in words before anything is spent, and a queued job is never
 * described as a running one.
 */
import { useEffect, useMemo, useState } from "react";
import type { Crawler, FetchOptions, FetchWindow, Preflight } from "@/lib/api";
import { crawl } from "@/lib/api";
import { crawlerName } from "@/lib/crawlers";
import {
  Banner,
  Button,
  Card,
  CardHeader,
  Checkbox,
  Field,
  RadioGroup,
  Select,
} from "@/components";

interface Props {
  options: FetchOptions;
  /** The roster as it stands, with no target in mind. See `crawlers` below. */
  fleet: Crawler[];
  onLaunched: (launchId: string, message: string) => void;
  onError: (message: string) => void;
  /** A channel handed over from another screen, filled in rather than launched. */
  initialTarget?: string;
  /**
   * Fix the target and show it rather than offering a box.
   *
   * For the Investigation screen, where the channel is not a question: the case file on the
   * page IS the target, and an editable field there invites reading one channel while looking
   * at another. Everything below the target stays exactly as it is, because the window is the
   * same decision on both screens and two forms for it would drift.
   */
  lockedTarget?: string | null;
  /** What to call the button. "Read this channel" is wrong when more of it was read already. */
  submitLabel?: string;
  /** Dropped when the target is locked: the case file already carries the channel's name. */
  title?: string;
}

export function LaunchForm({
  options, fleet, onLaunched, onError, initialTarget = "",
  lockedTarget = null, submitLabel = "Read this channel", title = "Read a channel",
}: Props) {
  // Filled in, never submitted. Arriving from Investigation says which channel is meant, not
  // that anybody agreed to spend an account on it -- the window below is still a decision.
  const [target, setTarget] = useState(lockedTarget ?? initialTarget);
  const [plan, setPlan] = useState<Preflight | null>(null);
  const [everything, setEverything] = useState(false);
  const [depth, setDepth] = useState(500);
  const [oldestFirst, setOldestFirst] = useState(false);
  const [content, setContent] = useState("");
  const [media, setMedia] = useState("");
  const [noMedia, setNoMedia] = useState(false);
  const [search, setSearch] = useState("");
  const [beforeDate, setBeforeDate] = useState("");
  const [stopDate, setStopDate] = useState("");
  const [accountId, setAccountId] = useState<string>("");
  const [busy, setBusy] = useState(false);

  // React Router keeps this screen mounted when only the query string changes, so a second
  // hand-over from Investigation would leave the first channel in the box. useState alone
  // runs once.
  useEffect(() => {
    if (lockedTarget) setTarget(lockedTarget);
    else if (initialTarget) setTarget(initialTarget);
  }, [initialTarget, lockedTarget]);

  // The plan is re-read as the target settles, not on every keystroke: it is a database round
  // trip, and a half-typed handle is the ordinary state of a box somebody is typing in.
  useEffect(() => {
    const text = target.trim();
    if (!text) {
      setPlan(null);
      return;
    }
    let live = true;
    const timer = window.setTimeout(() => {
      crawl
        .preflight(text)
        .then((result) => live && setPlan(result))
        .catch(() => live && setPlan(null));
    }, 350);
    return () => {
      live = false;
      window.clearTimeout(timer);
    };
  }, [target]);

  // The roster is shown whether or not a target has been typed. Preflight's copy replaces it
  // the moment there is one, because only that copy knows the two blockers that depend on the
  // target: no read access to THIS channel, and a resolve budget this job would actually
  // spend. Before that the list is still correct, just less specific — and an empty control
  // with one option reads as "there are no other crawlers", which is a different claim.
  const crawlers = plan?.crawlers ?? fleet;
  const chosen = crawlers.find((c) => String(c.account_id) === accountId) ?? null;

  const narrowed = Boolean(search.trim()) || media !== "" || content !== "";
  const downloads = content === "text" ? false : !noMedia;

  const accountOptions = useMemo(
    () => [
      { value: "", label: "Any available crawler (recommended)" },
      ...crawlers.map((c) => ({ value: String(c.account_id), label: labelFor(c) })),
    ],
    [crawlers],
  );

  async function submit() {
    setBusy(true);
    try {
      const window_: FetchWindow = {
        limit: everything ? null : depth,
        everything,
        oldest_first: oldestFirst,
        before_date: beforeDate || null,
        stop_date: stopDate || null,
        search: search.trim(),
        media,
        content,
        download_media: downloads,
      };
      const result = await crawl.launch({
        target: target.trim(),
        window: window_,
        account_id: accountId ? Number(accountId) : null,
      });
      onLaunched(result.launch_id, result.message);
    } catch (error) {
      onError(error instanceof Error ? error.message : "Could not launch.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader title={title} />
      <div className="space-y-4 px-4 py-4">
        {lockedTarget ? (
          <p className="text-sm text-ink-faint">
            Reading{" "}
            <span className="font-mono text-xs text-ink-body">{lockedTarget}</span>. The
            settings below decide what is read, and how much of an account it spends.
          </p>
        ) : (
          <Field
            label="Channel to read"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            placeholder="@handle, https://t.me/handle, a t.me/+invite, or a numeric channel id"
            hint="A channel nobody has crawled works too. It is identified first, then read with the settings below."
            error={plan && !plan.parsed ? plan.problem : undefined}
          />
        )}

        {plan?.parsed && <TargetNote plan={plan} />}

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-3">
            <Checkbox
              label="Read the entire channel history"
              checked={everything}
              onChange={(e) => setEverything(e.target.checked)}
              hint="No message limit at all. It holds one account on this channel until it finishes, which is hours on a large one."
            />
            <Field
              label="How many messages"
              type="number"
              min={1}
              max={options.max_messages}
              step={50}
              value={depth}
              disabled={everything}
              onChange={(e) => setDepth(Number(e.target.value) || 1)}
              hint={`${options.max_messages.toLocaleString()} is the ceiling for one numbered pass, and a typed number is capped because a typo should be.`}
            />
            <div className="flex flex-wrap gap-1.5">
              {options.presets.map((value) => (
                <Button
                  key={value}
                  variant="secondary"
                  disabled={everything}
                  onClick={() => setDepth(value)}
                  className="h-control-sm px-2.5"
                >
                  {value.toLocaleString()}
                </Button>
              ))}
            </div>
          </div>

          <div className="space-y-3">
            <RadioGroup
              label="Read from"
              value={oldestFirst ? "old" : "new"}
              onChange={(v) => setOldestFirst(v === "old")}
              options={[
                { value: "new", label: "Newest first" },
                { value: "old", label: "Oldest first" },
              ]}
            />
            <RadioGroup
              label="What to keep"
              value={content}
              onChange={setContent}
              options={options.content}
            />
            <Checkbox
              label="Do not download attachments"
              checked={noMedia}
              disabled={content === "text"}
              onChange={(e) => setNoMedia(e.target.checked)}
              hint="Measured at 58x faster on a media-heavy channel. The posts, links, wallets and numbers are still collected; the files are not, so no image search, no OCR text, no .apk."
            />
          </div>
        </div>

        <details className="rounded border border-surface-line bg-surface-page px-3 py-2">
          <summary className="cursor-pointer text-md text-ink-body">
            Narrow it down: dates, a search term, one media type
          </summary>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            <Field
              label="Only messages posted before"
              type="date"
              value={beforeDate}
              onChange={(e) => setBeforeDate(e.target.value)}
            />
            <Field
              label="Stop when it reaches"
              type="date"
              value={stopDate}
              onChange={(e) => setStopDate(e.target.value)}
              hint="Telegram has no lower bound, so this is applied while reading and only ever ends a pass early."
            />
            <Field
              label="Containing this text"
              value={search}
              maxLength={options.search_max}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="upi, withdraw, a domain, a phone number…"
              hint="Telegram searches the whole history, not the part we have stored, but it does not look inside images."
            />
            <Select
              label="Only this kind"
              value={media}
              onChange={(e) => setMedia(e.target.value)}
              options={options.media}
            />
          </div>
        </details>

        <Select
          label="Run it as"
          value={accountId}
          onChange={(e) => setAccountId(e.target.value)}
          options={accountOptions}
        />

        {chosen && chosen.blockers.length > 0 && (
          <Banner tone="warning">
            <span className="font-semibold">{chosen.name}</span> cannot take this right now:{" "}
            {chosen.blockers.join("; ")}. A pinned task is claimable by that account and no
            other, so it will wait rather than move to a crawler that is free.
          </Banner>
        )}

        <Plan
          narrowed={narrowed}
          everything={everything}
          downloads={downloads}
          searching={Boolean(search.trim())}
          account={chosen}
        />

        <Button
          variant="primary"
          full
          disabled={busy || !target.trim() || (plan !== null && !plan.parsed)}
          onClick={submit}
        >
          {busy ? "Queueing…" : submitLabel}
        </Button>
      </div>
    </Card>
  );
}

/** What the target is, and what the crawl already decided about it. */
function TargetNote({ plan }: { plan: Preflight }) {
  return (
    <div className="space-y-2">
      <p className="text-base text-ink-muted">
        {plan.known ? (
          <>
            Already on file as <span className="text-ink-head">{plan.title ?? plan.identifier}</span>
            {plan.oldest_message_id !== null && plan.newest_message_id !== null && (
              <>
                {" "}· messages {plan.oldest_message_id?.toLocaleString()} to{" "}
                {plan.newest_message_id?.toLocaleString()} are stored.
              </>
            )}{" "}
            No resolve is needed, so this spends no resolve budget.
          </>
        ) : (
          <>
            Not on file yet. It is identified first, which spends one resolve from the hourly
            budget, and then read.
          </>
        )}
      </p>
      {plan.settled && (
        <Banner tone="notice">
          The crawl settled this earlier: {plan.settled.why}. You can still read it, since a person
          typing the target is the strongest signal the system gets, but it is worth knowing
          before waiting for the same answer.
        </Banner>
      )}
    </div>
  );
}

/** The plan and its costs, in words, before the button is pressed. */
function Plan({
  narrowed,
  everything,
  downloads,
  searching,
  account,
}: {
  narrowed: boolean;
  everything: boolean;
  downloads: boolean;
  searching: boolean;
  account: Crawler | null;
}) {
  const notes: string[] = [];
  if (narrowed)
    notes.push(
      "This is a narrowed read. The messages are stored as evidence, but the risk score will NOT be recomputed from them, because a filtered sample is not the channel. Use “Re-scan stored messages” afterwards.",
    );
  if (searching)
    notes.push(
      "It goes through Telegram’s search, which is a different call from an ordinary history read and carries its own rate limit.",
    );
  if (everything)
    notes.push(
      `The whole history has no upper bound. This holds ${
        account ? account.name : "one account"
      } on this one channel until it finishes, and the rest of the queue waits on it.${
        downloads ? " Consider not downloading attachments, usually the difference between hours and minutes." : ""
      }`,
    );
  if (!downloads)
    notes.push(
      "Attachments will not be downloaded. Posts and every indicator in them are still collected, but the files are not fetched: no image search, no OCR, no .apk. Telegram file references expire, so collecting them later means reading these messages again.",
    );

  if (notes.length === 0) return null;
  return (
    <div className="space-y-1.5 rounded border border-surface-line bg-surface-page px-3 py-2.5">
      {notes.map((note) => (
        <p key={note.slice(0, 24)} className="text-sm text-risk-med-text">
          {note}
        </p>
      ))}
    </div>
  );
}

/** An account's label: the numbers an analyst judges the wait by, and what stops it. */
function labelFor(c: Crawler): string {
  const marks: string[] = [];
  if (c.resolve_cap) marks.push(`resolves ${c.resolves_used}/${c.resolve_cap}`);
  marks.push(c.worker_running ? "worker running" : "no worker up");
  return `${crawlerName(c)}: ${[...c.blockers, ...marks].join(", ")}`;
}
