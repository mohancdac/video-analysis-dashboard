/**
 * The crawler accounts: add one, sign one in, pace it, run it, read its log.
 *
 * Two budgets are shown per account and the difference is the finding: the cap is read once
 * at worker startup, so an edit applies to the *next* start. With one number a worker on a
 * stale budget is indistinguishable from one running the configured value.
 */
import { useCallback, useRef, useState } from "react";
import type { AccountDetails, CrawlAccount } from "@/lib/api";
import { control } from "@/lib/api";
import { useTelegramLogin } from "@/lib/useTelegramLogin";
import {
  Banner, Button, Card, CardHeader, Checkbox, EmptyState, Field, Loading, LogTail, Mono, Pill,
} from "@/components";
import { AccountLogin } from "./AccountLogin";
import { AddAccountCard } from "./AddAccountCard";

function uptime(seconds: number | null): string {
  if (!seconds) return "";
  if (seconds < 90) return `${Math.round(seconds)}s`;
  if (seconds < 5400) return `${Math.floor(seconds / 60)}m`;
  return `${(seconds / 3600).toFixed(1)}h`;
}

export function WorkersTab({ accounts, loading, onChanged, onNotify, removedCount,
                             showRemoved, onShowRemoved }: {
  accounts: CrawlAccount[];
  loading: boolean;
  onChanged: () => void;
  onNotify: (tone: "ok" | "error", text: string) => void;
  /** How many are off the list, whether or not they are being shown. */
  removedCount: number;
  showRemoved: boolean;
  onShowRemoved: (show: boolean) => void;
}) {
  const [busy, setBusy] = useState(false);
  // One at a time: every open panel is its own poll, and an analyst reads one worker.
  // A set, not one session: an operator comparing two workers wants both logs on screen.
  // Each open panel is its own poller, which is why this was one at a time -- with four
  // accounts that is four small tail requests, and closing a panel unmounts its poller.
  const [openLogs, setOpenLogs] = useState<Set<string>>(new Set());
  const toggleLog = (session: string, open: boolean) =>
    setOpenLogs((prev) => {
      const next = new Set(prev);
      if (open) next.add(session);
      else next.delete(session);
      return next;
    });
  const [caps, setCaps] = useState<Record<string, string>>({});
  const [openRemove, setOpenRemove] = useState("");
  // The session whose removal has been confirmed. One at a time, so a tick left on one
  // card cannot arm the button on another.
  const [removeArmed, setRemoveArmed] = useState("");
  // A session being signed in that has no phone on file, and the number typed for it.
  // The roster is not the only place a number can be known — `vedant_session` holds the
  // sole access to 1,622 channels and carries no phone at all, so refusing to sign it in
  // for want of one would block the recovery this panel exists to do.
  const [askPhone, setAskPhone] = useState("");
  const [typedPhone, setTypedPhone] = useState("");

  // Set only while a *new* account's sign-in is in flight, so the roster entry is written
  // when that sign-in succeeds and never for a re-login of an account already on the roster.
  const registering = useRef<{ session: string; details: AccountDetails } | null>(null);

  const signedIn = useCallback(async (session: string, message: string) => {
    const pending = registering.current;
    registering.current = null;
    setAskPhone("");
    if (pending && pending.session === session) {
      try {
        await control.saveAccount(session, pending.details);
      } catch (error) {
        // The session file exists and is signed in; only the roster write failed. Say which,
        // because "adding the account failed" would send somebody through the login again.
        onNotify("error", `Signed in, but the roster entry was not saved: ${
          error instanceof Error ? error.message : "unknown error"}`);
        onChanged();
        return;
      }
      onNotify("ok", `${message} Added to the roster.`);
    } else {
      onNotify("ok", message);
    }
    onChanged();
  }, [onChanged, onNotify]);

  const login = useTelegramLogin(signedIn);

  async function act(what: () => Promise<unknown>, done: string) {
    setBusy(true);
    try {
      await what();
      onNotify("ok", done);
      onChanged();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "That did not work.");
    } finally {
      setBusy(false);
    }
  }

  function addAccount(session: string, details: AccountDetails) {
    registering.current = { session, details };
    void login.begin(session, details.phone, {
      apiId: details.api_id,
      apiHash: details.api_hash,
    });
  }

  function saveCap(account: CrawlAccount) {
    const typed = Number(caps[account.session]);
    void act(() => control.setRateLimit(account.session, typed),
             `${account.name} will resolve at ${typed}/hr from its next start.`)
      .then(() => setCaps((current) => {
        const next = { ...current };
        delete next[account.session];
        return next;
      }));
  }

  if (loading) return <Loading label="Reading the workers" />;

  return (
    <div className="space-y-5">
      <Card className="p-4">
        <CardHeader
          title="All workers"
          action={
            <div className="flex gap-2">
              <Button disabled={busy}
                      onClick={() => act(control.startAll, "Started every stopped worker.")}>
                Start all
              </Button>
              <Button variant="danger" disabled={busy}
                      onClick={() => act(control.stopAll, "Stopped every running worker.")}>
                Stop all
              </Button>
            </div>
          }
        />
        <p className="pt-2 text-sm text-ink-faint">
          A worker reads its configuration once at startup, so a tuning change needs the
          worker restarted before it applies.
        </p>
        {removedCount > 0 && (
          <p className="pt-2 text-sm text-ink-faint">
            {removedCount} account{removedCount === 1 ? " is" : "s are"} off this list. Nothing
            was deleted. Each keeps its channel access, and signing one in brings it back.{" "}
            <Button variant="link" className="px-0"
                    onClick={() => onShowRemoved(!showRemoved)}>
              {showRemoved ? "Hide them" : "Show removed"}
            </Button>
          </p>
        )}
      </Card>

      <AddAccountCard disabled={login.stage !== "idle"} busy={login.busy && !login.session}
                      onSubmit={addAccount} />

      {/* The new-account flow: the card above starts it and there is no account row yet to
          hang it on. A re-login renders inside its own row instead. */}
      {login.stage !== "idle" && !accounts.some((a) => a.session === login.session) && (
        <Card className="p-4"><AccountLogin login={login} /></Card>
      )}
      {login.stage === "idle" && login.note && (
        <Banner tone={login.note.tone}>{login.note.text}</Banner>
      )}

      {accounts.length === 0 ? (
        <Card className="p-6">
          <EmptyState kind="crawl" title="No crawler accounts"
                      detail="No Telegram session is configured on this machine. Add a number above." />
        </Card>
      ) : (
        accounts.map((a) => (
          <Card key={a.session} className="p-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-md font-semibold text-ink-head">{a.name}</span>
                  <Pill tone={a.running ? "running" : "quiet"}>
                    {a.running ? "running" : "stopped"}
                  </Pill>
                  {a.authorized === false && <Pill tone="stalled">logged out</Pill>}
                  {a.removed && <Pill tone="quiet">removed</Pill>}
                  {!a.runnable_here && <Pill tone="quiet">no session here</Pill>}
                  {a.flood_until && <Pill tone="waiting">flood wait</Pill>}
                </div>
                <div className="mt-1 text-sm text-ink-faint">
                  <Mono>{a.session}</Mono>
                  {a.phone && <span> · {a.phone}</span>}
                  {a.db_name && a.db_name !== a.name && (
                    <span> · database calls it <Mono>{a.db_name}</Mono></span>
                  )}
                  {a.running && a.pid ? ` · pid ${a.pid} · up ${uptime(a.uptime)}` : " · not running"}
                  {a.db_status ? ` · health: ${a.db_status}` : ""}
                  {a.live_budget !== null
                    ? ` · budget ${a.live_budget}/hr${a.live_invite_budget !== null ? `, invites ${a.live_invite_budget}/hr` : ""}`
                    : a.running
                      ? " · budget unknown (started before this was recorded)"
                      : ""}
                </div>
              </div>
              <div className="flex gap-2">
                {a.removed ? (
                  <Button variant="primary" disabled={busy}
                          onClick={() => act(() => control.restoreAccount(a.session),
                                             `${a.name} is back on the list.`)}>
                    Put it back
                  </Button>
                ) : null}
                {/* Offered on a removed card too. Signing the account in is the undo the
                    operator will reach for, and the flag clears itself on success, so refusing
                    it here would make them press "Put it back" first for no reason. */}
                {a.authorized !== true && (
                  <Button variant="primary"
                          disabled={busy || login.stage !== "idle" || askPhone === a.session}
                          onClick={() => {
                            if (a.phone) { void login.begin(a.session, a.phone); return; }
                            setAskPhone(a.session);
                            setTypedPhone("");
                          }}>
                    Log in
                  </Button>
                )}
                {a.removed ? null : a.running ? (
                  <Button variant="danger" disabled={busy}
                          onClick={() => act(() => control.stopWorker(a.session),
                                             `Stopped ${a.name}.`)}>
                    Stop
                  </Button>
                ) : (
                  <Button disabled={busy || !a.authorized || !a.runnable_here}
                          onClick={() => act(() => control.startWorker(a.session),
                                             `Started ${a.name}.`)}>
                    Start
                  </Button>
                )}
              </div>
            </div>

            {askPhone === a.session && login.stage === "idle" && (
              <div className="mt-3 space-y-3 rounded border border-accent-line bg-accent-fill p-3">
                <p className="text-base text-ink-body">
                  There is no phone number on file for <Mono>{a.session}</Mono>. Telegram sends
                  the code to the number itself, so it has to be typed here.
                </p>
                <div className="w-64">
                  <Field label="Phone" value={typedPhone} placeholder="+91…"
                         onChange={(e) => setTypedPhone(e.target.value)}
                         hint="With the country code, as the account is registered." />
                </div>
                <div className="flex gap-2">
                  <Button variant="primary"
                          disabled={login.busy || typedPhone.trim().length < 3}
                          onClick={() => void login.begin(a.session, typedPhone.trim())}>
                    Send login code
                  </Button>
                  <Button onClick={() => setAskPhone("")}>Cancel</Button>
                </div>
              </div>
            )}

            {login.session === a.session && <AccountLogin login={login} />}

            {!a.runnable_here && (
              <Banner tone="warning">
                The database knows this account but there is no session file for it on this
                machine, so it cannot be started here. That still matters: an{" "}
                <span className="font-semibold">access_hash is issued per account</span>, so
                this one may be the only account able to read some channels, and a fetch
                pinned to it would wait forever. Signing it in here creates the session file.
              </Banner>
            )}

            {a.authorized === false && (
              <Banner tone="warning">
                This session is logged out. A logged-out session looks fine in the database
                right up until the worker dies on the login prompt. Use{" "}
                <span className="font-semibold">Log in</span> above before starting it.
              </Banner>
            )}

            {a.budget_drift && (
              <Banner tone="warning">
                Running at <span className="font-semibold">{a.live_budget}/hr</span> but the
                roster now says <span className="font-semibold">{a.configured_budget}/hr</span>.
                The cap is read once at startup, so restart it to apply.
              </Banner>
            )}

            {a.removed ? (
              <Banner tone="notice">
                Off the list, and nothing was deleted. Its{" "}
                <span className="font-semibold">channel access is intact</span>. Sign the
                account in, or press <span className="font-semibold">Put it back</span>, and
                it returns exactly as it was.
              </Banner>
            ) : (
            <div className="mt-3 flex flex-wrap items-center gap-3">
              <div className="w-32">
                <Field
                  label="Resolves/hour"
                  inputMode="numeric"
                  value={caps[a.session] ?? String(a.configured_budget ?? "")}
                  onChange={(e) => setCaps({ ...caps, [a.session]: e.target.value })}
                />
              </div>
              <Button
                className="mt-6"
                disabled={busy || caps[a.session] === undefined
                          || !Number.isInteger(Number(caps[a.session]))
                          || Number(caps[a.session]) === a.configured_budget}
                onClick={() => saveCap(a)}
              >
                Save cap
              </Button>
              <span className="mt-6 text-sm text-ink-faint">
                Read once at startup, so a change applies at this account's next start.
              </span>
            </div>
            )}

            {!a.removed && (
            <details className="mt-3" open={openRemove === a.session}
                     onToggle={(e) => {
                       setOpenRemove(e.currentTarget.open ? a.session : "");
                       setRemoveArmed("");
                     }}>
              <summary className="cursor-pointer text-sm text-ink-faint">
                Remove from this list
              </summary>
              <div className="mt-2 space-y-2">
                <p className="text-sm text-ink-faint">
                  Takes it off this list and stops any worker claiming for it. Both rosters,
                  because the two disagree and an account only the database knows was
                  previously reported as removed while nothing happened at all.
                </p>
                <p className="text-sm text-ink-faint">
                  <span className="font-semibold">Nothing is deleted.</span> The{" "}
                  <Mono>.session</Mono> file stays on disk and so does everything the account
                  has read, including the <Mono>access_hash</Mono> rows that for most accounts
                  here are the only way to reach the majority of the channels they have seen.
                  Signing the account in again brings it back with all of it, and{" "}
                  <span className="font-semibold">Show removed</span> above finds it in the
                  meantime.
                </p>
                <Checkbox
                  label={`Remove ${a.name} from the list`}
                  checked={removeArmed === a.session}
                  onChange={(e) => setRemoveArmed(e.target.checked ? a.session : "")}
                />
                <Button variant="danger"
                        disabled={busy || removeArmed !== a.session}
                        onClick={() => act(() => control.removeAccount(a.session, false),
                                           `${a.name} is off the list. Nothing was deleted.`)}>
                  Remove it
                </Button>
              </div>
            </details>
            )}

            {a.has_log && (
              <details
                className="mt-3"
                open={openLogs.has(a.session)}
                onToggle={(e) => toggleLog(a.session, e.currentTarget.open)}
              >
                <summary className="cursor-pointer text-md text-ink-body">
                  Log{a.running ? " (live)" : ""}
                </summary>
                {/* Mounted only while open, so a panel nobody is reading polls nothing.
                    `open` stays controlled so closing one unmounts its poller rather than
                    leaving it running behind a collapsed summary. */}
                {openLogs.has(a.session) && (
                  <div className="mt-2">
                    <LogTail src={`/api/workers/${encodeURIComponent(a.session)}/log`} running={a.running} />
                  </div>
                )}
              </details>
            )}
          </Card>
        ))
      )}
    </div>
  );
}
