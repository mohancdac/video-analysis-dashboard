/**
 * Credentials a sister project calls the API with.
 *
 * A machine, not a person: kept in its own table so a `role` typo in the analyst registry can
 * never hand somebody's permissions to a process. The token is returned by the call that
 * issues it and by nothing else — it is stored only as a hash, so there is no second chance
 * to read it and no audit entry carries it.
 */
import { useCallback, useEffect, useState } from "react";
import type { ServiceCredential } from "@/lib/api";
import { services } from "@/lib/api";
import {
  Banner, Button, Card, CardHeader, Column, CopyButton, EmptyState, Field, Loading, Mono,
  Pill, Table, HALF_PANEL_HEIGHT,
} from "@/components";

function when(value: string | null) {
  return value ? value.slice(0, 16).replace("T", " ") : "—";
}

/** Live, expired or revoked. Expiry is read here so a stale credential is not shown as live. */
function state(row: ServiceCredential): { tone: "done" | "quiet" | "stalled"; label: string } {
  if (row.revoked_at) return { tone: "stalled", label: "revoked" };
  if (row.expires_at && Date.parse(row.expires_at) < Date.now()) {
    return { tone: "quiet", label: "expired" };
  }
  return { tone: "done", label: "live" };
}

export function ServicePanel({ onNotify }: {
  onNotify: (tone: "ok" | "error", text: string) => void;
}) {
  const [rows, setRows] = useState<ServiceCredential[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [days, setDays] = useState("365");
  // Held here and nowhere else. The API cannot show it a second time.
  const [issued, setIssued] = useState<{ name: string; token: string } | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setRows((await services.list()).services);
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "Could not read the credentials.");
    } finally {
      setLoading(false);
    }
  }, [onNotify]);

  useEffect(() => { void load(); }, [load]);

  const lifetime = Number(days);
  const badLifetime = !Number.isInteger(lifetime) || lifetime < 1 || lifetime > 3650;
  // The API normalizes to [a-z0-9-]. Saying so before typing beats refusing afterwards.
  const badName = name.trim() !== "" && !/^[a-z0-9][a-z0-9-]*$/.test(name.trim());

  async function issue() {
    setBusy(true);
    try {
      const result = await services.issue(name.trim(), description.trim(), lifetime);
      setIssued({ name: result.name, token: result.token });
      setName("");
      setDescription("");
      await load();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "Could not issue it.");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(row: ServiceCredential) {
    setBusy(true);
    try {
      const result = await services.revoke(row.name, "revoked from the Analysts page");
      onNotify(result.revoked ? "ok" : "error",
               result.revoked ? `${row.name} can no longer call the API.` : result.note);
      await load();
    } catch (error) {
      onNotify("error", error instanceof Error ? error.message : "Could not revoke it.");
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<ServiceCredential>[] = [
    {
      key: "name",
      header: "Service",
      render: (row) => (
        <div>
          <Mono className="text-ink-head">{row.name}</Mono>
          {row.description && (
            <div className="mt-0.5 text-sm text-ink-faint">{row.description}</div>
          )}
        </div>
      ),
    },
    {
      key: "state",
      header: "State",
      render: (row) => {
        const shown = state(row);
        return (
          <div className="flex flex-col gap-1">
            <span><Pill tone={shown.tone}>{shown.label}</Pill></span>
            {row.revoked_why && (
              <span className="text-xs text-ink-faint">{row.revoked_why}</span>
            )}
          </div>
        );
      },
    },
    {
      key: "issued",
      header: "Issued",
      render: (row) => (
        <span className="text-ink-muted">{when(row.created_at)} by {row.created_by}</span>
      ),
    },
    {
      key: "expires",
      header: "Expires",
      render: (row) => <span className="text-ink-muted">{when(row.expires_at)}</span>,
    },
    {
      key: "seen",
      header: "Last used",
      // Never used and used long ago are different findings, and a credential nobody has
      // called is the one worth revoking first.
      render: (row) => (
        <span className="text-ink-muted">
          {row.last_seen_at ? when(row.last_seen_at) : "never used"}
        </span>
      ),
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (row) => (
        row.revoked_at ? null : (
          <Button variant="link" disabled={busy} onClick={() => void revoke(row)}>
            Revoke
          </Button>
        )
      ),
    },
  ];

  return (
    <Card className="mb-6">
      <CardHeader title="Sister-project credentials" />

      <div className="px-4 py-4">
        <p className="text-sm text-ink-faint">
          A token lets another project read this API and start work in it under its own name,
          rather than an analyst's. It is a machine and not a person: what it may do comes from
          the service grant table, and it holds nobody's account.
        </p>

        {issued && (
          <div className="mt-3">
            <Banner tone="notice">
              <div className="font-semibold">Token for {issued.name}</div>
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Mono className="select-all rounded-sm border border-accent-line bg-surface-page px-2 py-1 text-md text-ink-head">
                  {issued.token}
                </Mono>
                <CopyButton text={issued.token} />
              </div>
              <div className="mt-2 text-sm">
                Shown once. Only a hash is kept, so this cannot be read again, so copy it into
                the other project now. If it is lost, revoke this credential and issue another.
              </div>
              <div className="mt-2.5">
                <Button onClick={() => setIssued(null)}>Done</Button>
              </div>
            </Banner>
          </div>
        )}

        <div className="mt-3 flex flex-wrap items-start gap-3">
          <div className="w-52">
            <Field label="Name" value={name} placeholder="case-tracker"
                   onChange={(e) => setName(e.target.value)}
                   error={badName ? "Lower-case letters, digits and hyphens." : undefined} />
          </div>
          <div className="w-72">
            <Field label="What it is for" value={description}
                   placeholder="pulls high-risk channels nightly"
                   onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="w-36">
            <Field label="Days valid" value={days} inputMode="numeric"
                   onChange={(e) => setDays(e.target.value)}
                   error={badLifetime ? "1 to 3650." : undefined} />
          </div>
          <Button variant="primary" className="mt-6"
                  disabled={busy || name.trim() === "" || badName || badLifetime}
                  onClick={() => void issue()}>
            Issue a token
          </Button>
        </div>
      </div>

      {loading && !rows ? (
        <Loading label="Reading the credentials" />
      ) : (
        <Table
          maxHeight={HALF_PANEL_HEIGHT}
          columns={columns}
          rows={rows ?? []}
          rowKey={(row) => row.service_id}
          empty={
            <EmptyState kind="crawl" title="No credentials issued"
                        detail="Nothing but a signed-in analyst can call this API yet." />
          }
        />
      )}
    </Card>
  );
}
