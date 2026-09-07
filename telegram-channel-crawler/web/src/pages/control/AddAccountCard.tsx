/**
 * Add a Telegram number and sign it in.
 *
 * More accounts is the only structural answer to throughput — the resolve budget is
 * per-account and read once at worker startup — so this is the panel that actually changes
 * what the crawl can do in a day.
 */
import { useState } from "react";
import type { AccountDetails } from "@/lib/api";
import { Banner, Button, Card, CardHeader, Field } from "@/components";

export function AddAccountCard({ disabled, busy, onSubmit }: {
  /** True while a login is already in progress. The server holds one pending client. */
  disabled: boolean;
  busy: boolean;
  onSubmit: (session: string, details: AccountDetails) => void;
}) {
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [session, setSession] = useState("");
  const [apiId, setApiId] = useState("");
  const [apiHash, setApiHash] = useState("");
  const [cap, setCap] = useState("");

  const capNumber = cap.trim() === "" ? null : Number(cap);
  const capBad = capNumber !== null && !Number.isInteger(capNumber);
  const idNumber = apiId.trim() === "" ? null : Number(apiId);
  const idBad = idNumber !== null && !Number.isInteger(idNumber);
  const ready = phone.trim().length > 2 && session.trim() !== "" && !capBad && !idBad;

  function submit() {
    const target = session.trim();
    onSubmit(target, {
      name: name.trim() || target,
      phone: phone.trim(),
      api_id: idNumber,
      api_hash: apiHash.trim(),
      resolves_per_hour: capNumber,
    });
  }

  return (
    <Card className="p-4">
      <CardHeader title="Add a number" />

      <p className="pt-2 text-sm text-ink-faint">
        Every account shares the same queue, so a fresh number carries on the crawl where a
        flood-locked one stopped. The roster entry is written once the sign-in succeeds, and a
        number that never signs in is never added.
      </p>

      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field label="Label" value={name} placeholder="acct2"
               onChange={(e) => setName(e.target.value)}
               hint="What the Control Center calls it. Defaults to the session name." />
        <Field label="Phone" value={phone} placeholder="+91…"
               onChange={(e) => setPhone(e.target.value)}
               hint="With the country code." />
        <Field label="Session name" value={session} placeholder="crawler_session2"
               onChange={(e) => setSession(e.target.value)}
               hint="Names the .session file on this machine. It cannot be changed later." />
      </div>

      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Field label="API ID (optional)" value={apiId} placeholder="123456"
               inputMode="numeric" onChange={(e) => setApiId(e.target.value)}
               error={idBad ? "A whole number, from my.telegram.org." : undefined} />
        <Field label="API hash (optional)" type="password" value={apiHash}
               autoComplete="off" onChange={(e) => setApiHash(e.target.value)}
               hint="Stored on the server. It is never read back to this page." />
        <Field label="Resolves/hour (optional)" value={cap} inputMode="numeric"
               onChange={(e) => setCap(e.target.value)}
               error={capBad ? "A whole number." : undefined}
               hint="Blank uses the global cap. Lower for a fresh number." />
      </div>

      <Banner tone="notice">
        Give each number its <span className="font-semibold">own</span> API ID and hash
        (my.telegram.org → API Development Tools). Leaving them blank falls back to the shared
        credentials in <span className="font-semibold">.env</span>, and a flag against that one
        app takes every account with it. The hourly resolve cap paces the number to how much
        Telegram trusts it: resolving usernames is the ban-prone call.
      </Banner>

      <div className="mt-3">
        <Button variant="primary" disabled={!ready || busy || disabled} onClick={submit}>
          {busy ? "Sending…" : "Send login code"}
        </Button>
        {disabled && (
          <span className="ml-3 text-sm text-ink-faint">
            Finish or cancel the sign-in below first.
          </span>
        )}
      </div>
    </Card>
  );
}
