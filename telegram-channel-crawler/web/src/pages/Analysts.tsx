/**
 * Analyst accounts. Admin-only.
 *
 * Two rules the screen must not soften. A temporary password is shown **once** and never
 * stored in readable form, so the moment it leaves this screen it is gone. And deactivating an
 * account ends every session it holds — without that the account is disabled while the person
 * stays signed in.
 */
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ApiError, analysts as api, type Analyst } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useToasts } from "@/lib/useToasts";
import { ServicePanel } from "./analysts/ServicePanel";
import {
  Banner,
  Button,
  Card,
  CardHeader,
  Column,
  EmptyState,
  Field,
  Loading,
  Mono,
  PageHeader,
  Select,
  Table,
  ToastStack,
  PANEL_HEIGHT,
} from "@/components";

const ROLES = [
  { value: "analyst", label: "Analyst" },
  { value: "admin", label: "Admin" },
];

function date(value: string | null) {
  return value ? value.slice(0, 16).replace("T", " ") : "—";
}

export function Analysts() {
  const { principal } = useAuth();
  const [rows, setRows] = useState<Analyst[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [username, setUsername] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [role, setRole] = useState("analyst");
  const [busy, setBusy] = useState(false);
  // Held here and nowhere else: the API returns it once and cannot show it again.
  const [issued, setIssued] = useState<{ username: string; password: string } | null>(null);
  const { messages, push, dismiss } = useToasts();

  const load = useCallback(async () => {
    setLoading(true);
    try {
      setRows((await api.list()).analysts);
    } catch (error) {
      push("error", error instanceof Error ? error.message : "Could not load the analysts.");
    } finally {
      setLoading(false);
    }
  }, [push]);

  useEffect(() => {
    void load();
  }, [load]);

  async function run(what: string, action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      push("ok", what);
      await load();
    } catch (error) {
      push("error", error instanceof ApiError ? error.message : `Could not ${what.toLowerCase()}.`);
    } finally {
      setBusy(false);
    }
  }

  async function onCreate(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await api.create(username.trim(), role, displayName.trim());
      setIssued({ username: username.trim(), password: result.temporary_password });
      setUsername("");
      setDisplayName("");
      await load();
    } catch (error) {
      push("error", error instanceof ApiError ? error.message : "Could not create the account.");
    } finally {
      setBusy(false);
    }
  }

  const columns: Column<Analyst>[] = [
    {
      key: "who",
      header: "Analyst",
      render: (row) => (
        <div>
          <span className="text-ink-head">{row.display_name || row.username}</span>
          <div className="mt-0.5">
            <Mono className="text-ink-faint">{row.username}</Mono>
          </div>
        </div>
      ),
    },
    { key: "role", header: "Role", render: (row) => <span className="text-ink-body">{row.role}</span> },
    {
      key: "state",
      header: "State",
      render: (row) => (
        <div className="flex flex-col gap-0.5">
          <span className={row.is_active ? "text-ink-body" : "text-risk-high-text"}>
            {row.is_active ? "Active" : "Deactivated"}
          </span>
          {row.must_change_password && (
            <span className="text-xs text-risk-med-text">temporary password</span>
          )}
          {row.locked_until && <span className="text-xs text-risk-high-text">locked out</span>}
        </div>
      ),
    },
    {
      key: "seen",
      header: "Last signed in",
      render: (row) => <span className="text-ink-muted">{date(row.last_login_at)}</span>,
    },
    {
      key: "actions",
      header: "",
      align: "right",
      render: (row) => {
        // An admin cannot deactivate or demote themselves; the API refuses it, and offering a
        // control that will be refused is worse than not offering it.
        const isSelf = row.analyst_id === principal?.analyst_id;
        return (
          <div className="flex justify-end gap-1.5">
            {row.locked_until && (
              <Button variant="link" disabled={busy}
                      onClick={() => void run("Unlocked", () => api.unlock(row.analyst_id))}>
                Unlock
              </Button>
            )}
            <Button
              variant="link"
              disabled={busy}
              onClick={() =>
                void (async () => {
                  setBusy(true);
                  try {
                    const r = await api.resetPassword(row.analyst_id);
                    setIssued({ username: row.username, password: r.temporary_password });
                    await load();
                  } catch (error) {
                    push("error", error instanceof ApiError ? error.message : "Could not reset it.");
                  } finally {
                    setBusy(false);
                  }
                })()
              }
            >
              Reset password
            </Button>
            {/* Ending sessions without deactivating: the account stays usable and every
                browser holding it is signed out. That is the answer to a laptop left open or
                a shared screen, where disabling the person is the wrong response. */}
            <Button
              variant="link"
              disabled={busy}
              onClick={() =>
                void run("Signed out everywhere", () => api.revokeSessions(row.analyst_id))
              }
            >
              Sign out everywhere
            </Button>
            {!isSelf && (
              <Button
                variant="link"
                disabled={busy}
                onClick={() =>
                  void run(
                    row.role === "admin" ? "Now an analyst" : "Now an admin",
                    () => api.setRole(row.analyst_id, row.role === "admin" ? "analyst" : "admin"),
                  )
                }
              >
                {row.role === "admin" ? "Make analyst" : "Make admin"}
              </Button>
            )}
            {!isSelf && (
              <Button
                variant="link"
                disabled={busy}
                onClick={() =>
                  void run(
                    row.is_active ? "Deactivated, and every session ended" : "Reactivated",
                    () => api.setActive(row.analyst_id, !row.is_active),
                  )
                }
              >
                {row.is_active ? "Deactivate" : "Reactivate"}
              </Button>
            )}
          </div>
        );
      },
    },
  ];

  return (
    <>
      <PageHeader
        title="Analysts"
        subtitle="Who may sign in, and what they may do. Deactivating an account also ends every session it holds; without that the account is disabled while the person stays signed in."
      />

      {issued && (
        <div className="mb-6">
          <Banner tone="notice">
            <div className="font-semibold">
              Temporary password for {issued.username}
            </div>
            <div className="mt-2">
              <Mono className="select-all rounded-sm border border-accent-line bg-surface-page px-2 py-1 text-md text-ink-head">
                {issued.password}
              </Mono>
            </div>
            <div className="mt-2 text-sm">
              Shown once and never stored in readable form, so copy it now. They cannot sign in
              until they replace it.
            </div>
            <div className="mt-2.5">
              <Button onClick={() => setIssued(null)}>Done</Button>
            </div>
          </Banner>
        </div>
      )}

      <ServicePanel onNotify={push} />

      <Card className="mb-6">
        <CardHeader title="Create an account" />
        <form className="flex items-end gap-3 p-4" onSubmit={onCreate}>
          <div className="w-56">
            <Field label="Username" value={username}
                   onChange={(e) => setUsername(e.target.value)} />
          </div>
          <div className="w-56">
            <Field label="Display name (optional)" value={displayName}
                   onChange={(e) => setDisplayName(e.target.value)} />
          </div>
          <div className="w-40">
            <Select label="Role" options={ROLES} value={role}
                    onChange={(e) => setRole(e.target.value)} />
          </div>
          <Button type="submit" variant="primary" disabled={busy || username.trim().length < 3}>
            Create
          </Button>
        </form>
      </Card>

      {loading && !rows ? (
        <Loading label="Reading the registry" />
      ) : (
        <Table
          maxHeight={PANEL_HEIGHT}
          columns={columns}
          rows={rows ?? []}
          rowKey={(row) => row.analyst_id}
          empty={
            <EmptyState
              kind="crawl"
              title="No accounts"
              detail="The registry is empty, which should not be possible while you are signed in."
            />
          }
        />
      )}

      <ToastStack messages={messages} onDismiss={dismiss} />
    </>
  );
}
