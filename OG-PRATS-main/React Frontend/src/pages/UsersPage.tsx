import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Users, Plus, X, CheckCircle2, Ban } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { PageHeader } from "../components/ui/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";

interface UserRow {
  id: string;
  username: string;
  full_name: string;
  email: string | null;
  role: string | null;
  is_active: boolean;
  last_login_at: string | null;
}

function CreateUserForm({ onCreated }: { onCreated: () => void }) {
  const [expanded, setExpanded] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("analyst");
  const [email, setEmail] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () =>
      apiPost<UserRow>("/users", {
        username, password, role, email: email || null, full_name: fullName || null,
      }),
    onSuccess: () => {
      setUsername(""); setPassword(""); setEmail(""); setFullName("");
      setExpanded(false);
      onCreated();
    },
    onError: (err) => setError(err instanceof Error ? err.message : "Failed to create user."),
  });

  if (!expanded) {
    return (
      <button className="btn-primary" onClick={() => setExpanded(true)} style={{ marginBottom: 16 }}>
        <Plus size={14} /> New User
      </button>
    );
  }

  return (
    <div className="info-grid" style={{ marginBottom: 16 }}>
      {error && <div className="alert alert-error info-full-width">{error}</div>}
      <div>
        <span className="info-label">Username *</span>
        <input type="text" value={username} onChange={(e) => setUsername(e.target.value)} />
      </div>
      <div>
        <span className="info-label">Password *</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </div>
      <div>
        <span className="info-label">Role</span>
        <select value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="analyst">Analyst</option>
          <option value="admin">Admin</option>
          <option value="m_admin">M-Admin</option>
        </select>
      </div>
      <div>
        <span className="info-label">Full Name</span>
        <input type="text" value={fullName} onChange={(e) => setFullName(e.target.value)} />
      </div>
      <div>
        <span className="info-label">Email</span>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} />
      </div>
      <div className="info-full-width" style={{ display: "flex", gap: 8 }}>
        <button
          className="btn-primary"
          disabled={mutation.isPending || username.trim().length < 3 || password.length < 8}
          onClick={() => mutation.mutate()}
        >
          {mutation.isPending ? "Creating…" : "Create User"}
        </button>
        <button className="btn-secondary" onClick={() => setExpanded(false)} disabled={mutation.isPending}>
          Cancel
        </button>
      </div>
    </div>
  );
}

function UserRowActions({ user, onChanged }: { user: UserRow; onChanged: () => void }) {
  const [resetting, setResetting] = useState(false);
  const [newPassword, setNewPassword] = useState("");
  const [error, setError] = useState<string | null>(null);

  const disableMutation = useMutation({
    mutationFn: () => apiPost<UserRow>(`/users/${user.id}/disable`),
    onSuccess: onChanged,
    onError: (err) => setError(err instanceof Error ? err.message : "Failed to disable user."),
  });

  const resetMutation = useMutation({
    mutationFn: () => apiPost<UserRow>(`/users/${user.id}/reset-password`, { new_password: newPassword }),
    onSuccess: () => { setResetting(false); setNewPassword(""); },
    onError: (err) => setError(err instanceof Error ? err.message : "Failed to reset password."),
  });

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 4 }}>
      <div className="icon-btn-group">
        {user.is_active && (
          <button className="link-button is-danger" onClick={() => disableMutation.mutate()} disabled={disableMutation.isPending}>
            <Ban size={12} /> Disable
          </button>
        )}
        <button className="link-button" onClick={() => setResetting((r) => !r)}>Reset Password</button>
      </div>
      {resetting && (
        <div style={{ display: "flex", gap: 6 }}>
          <input type="password" placeholder="New password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} />
          <button className="btn-secondary" disabled={resetMutation.isPending || newPassword.length < 8} onClick={() => resetMutation.mutate()}>
            {resetMutation.isPending ? "Saving…" : "Save"}
          </button>
        </div>
      )}
      {error && <span style={{ color: "var(--danger)", fontSize: 12 }}>{error}</span>}
    </div>
  );
}

export default function UsersPage() {
  const queryClient = useQueryClient();
  const { data, isPending, error, refetch } = useQuery({
    queryKey: ["users-admin"],
    queryFn: () => apiGet<UserRow[]>("/users"),
  });
  const [statusFilter, setStatusFilter] = useState<"active" | "disabled" | "all">("active");

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ["users-admin"] });
  }

  const filteredUsers = (data ?? []).filter((u) => {
    if (statusFilter === "active") return u.is_active;
    if (statusFilter === "disabled") return !u.is_active;
    return true;
  });

  return (
    <div className="page">
      <PageHeader icon={<Users size={22} />} title="Users" subtitle="Manage Admin, M-Admin, and Analyst accounts." />

      <CreateUserForm onCreated={refresh} />

      {error && <ErrorState title="Unable to load users" onRetry={() => refetch()} />}
      {isPending && <LoadingState label="Loading users…" />}

      {!isPending && !error && (data?.length ?? 0) > 0 && (
        <div className="filter-bar" style={{ marginBottom: 12 }}>
          <div className="filter-group">
            <span className="filter-label">Status</span>
            {(["active", "disabled", "all"] as const).map((s) => (
              <button
                key={s}
                className={`segmented-btn${statusFilter === s ? " is-active" : ""}`}
                onClick={() => setStatusFilter(s)}
              >
                {s === "active" ? "Active" : s === "disabled" ? "Disabled" : "All"}
              </button>
            ))}
          </div>
        </div>
      )}

      {!isPending && !error && (data?.length ?? 0) === 0 && <EmptyState icon={<Users size={19} />} title="No users found" />}
      {!isPending && !error && (data?.length ?? 0) > 0 && filteredUsers.length === 0 && (
        <EmptyState icon={<Users size={19} />} title={`No ${statusFilter} users.`} />
      )}

      {filteredUsers.length > 0 && (
        <div className="table-scroll">
        <table className="data-table">
          <thead>
            <tr>
              <th>Name</th><th>Username</th><th>Email</th><th>Role</th><th>Status</th><th>Last Login</th><th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {filteredUsers.map((u) => (
              <tr key={u.id}>
                <td>{u.full_name}</td>
                <td className="mono">{u.username}</td>
                <td>{u.email ?? "—"}</td>
                <td style={{ textTransform: "capitalize" }}>{u.role === "m_admin" ? "M-Admin" : u.role}</td>
                <td>
                  <span className={`badge ${u.is_active ? "badge-status-completed" : "badge-status-not_available"}`}>
                    {u.is_active ? <CheckCircle2 size={11} /> : <X size={11} />}
                    {u.is_active ? "Active" : "Disabled"}
                  </span>
                </td>
                <td>{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "Never"}</td>
                <td><UserRowActions user={u} onChanged={refresh} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      )}
    </div>
  );
}
