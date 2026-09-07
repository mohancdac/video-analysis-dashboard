import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Bell, CalendarDays, CheckCircle2, ClipboardList, Download, FilePlus2, LayoutDashboard,
  LogOut, RefreshCw, ScanSearch, Users, X as XIcon, Briefcase,
} from "lucide-react";
import { ErrorBoundary } from "./ErrorBoundary";
import { useAuth } from "../auth/AuthContext";
import { apiGet } from "../api/client";
import logo from "../assets/logo.jpg";
import UniversalSearchBox from "./UniversalSearchBox";

interface NavItem {
  to: string;
  label: string;
  icon: ReactNode;
  roles?: Array<"admin" | "analyst" | "m_admin">; // omit = every role
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    title: "Work",
    items: [
      { to: "/dashboard", label: "Dashboard", icon: <LayoutDashboard size={17} />, roles: ["admin", "m_admin"] },
      { to: "/my-work", label: "My Work", icon: <Briefcase size={17} />, roles: ["analyst"] },
      { to: "/complaints", label: "Complaints", icon: <ClipboardList size={17} /> },
      { to: "/complaints/new", label: "New Complaint", icon: <FilePlus2 size={17} />, roles: ["admin", "m_admin"] },
    ],
  },
  {
    title: "Intelligence",
    items: [
      { to: "/report-intelligence", label: "Report Repository", icon: <ScanSearch size={17} /> },
      { to: "/reverification", label: "Re-Resolution", icon: <RefreshCw size={17} /> },
    ],
  },
  {
    title: "Admin",
    items: [
      { to: "/daily-reports", label: "Daily Reports", icon: <CalendarDays size={17} />, roles: ["admin"] },
      { to: "/export", label: "Export", icon: <Download size={17} />, roles: ["admin", "m_admin"] },
      { to: "/users", label: "Users", icon: <Users size={17} />, roles: ["admin"] },
    ],
  },
];

function initialsOf(name: string | undefined): string {
  if (!name) return "?";
  const parts = name.trim().split(/\s+/);
  return ((parts[0]?.[0] ?? "") + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}

export default function AppShell() {
  const { user, logout } = useAuth();
  const location = useLocation();
  const navigate = useNavigate();

  const { data: notifData } = useQuery({
    queryKey: ["notifications-unread-count"],
    queryFn: () => apiGet<{ unread_count: number }>("/notifications", { limit: 1, unread_only: true }),
    refetchInterval: 30_000,
  });

  // Global re-verification job poller -- lives here (not inside the
  // Re-verification page component) specifically so a scan's completion
  // is detected even if the user has navigated to Dashboard, Daily
  // Reports, or anywhere else. The banner is dismissed by clearing
  // dismissedJobId; a completed job the user hasn't dismissed yet will
  // keep showing across page navigation until they act on it.
  const [dismissedJobId, setDismissedJobId] = useState<string | null>(null);
  const { data: reverifJob } = useQuery({
    queryKey: ["reverification-job-status"],
    queryFn: () => apiGet<{
      id: string; status: string; checked_count: number | null; recovered_count: number | null; error_count: number | null;
    } | null>("/reverification/job-status"),
    refetchInterval: (query) => (query.state.data?.status === "running" ? 3_000 : 15_000),
    enabled: user?.role === "admin",
  });
  const showCompletionBanner =
    reverifJob && reverifJob.status === "completed" && reverifJob.id !== dismissedJobId;

  return (
    <div className="app-shell-govt">
      <header className="govt-header">
        <div className="govt-header-left">
          <img src={logo} alt="OG-PRATS logo" className="govt-logo" />
          <div>
            <div className="govt-title">OG-PRATS</div>
            <div className="govt-subtitle">Online Gaming Promotion &amp; Regulatory Assessment Tracking System</div>
          </div>
        </div>
        <UniversalSearchBox />
        <div className="govt-header-right">
          <button className="icon-trigger" onClick={() => navigate("/notifications")} title="Notifications" aria-label="Notifications">
            <Bell size={16} />
            {notifData && notifData.unread_count > 0 && <span className="govt-badge">{notifData.unread_count}</span>}
          </button>
          <div className="govt-user-chip">
            <div className="govt-user-avatar">{initialsOf(user?.full_name)}</div>
            <div className="govt-user-block">
              <div className="govt-user-name">{user?.full_name}</div>
              <div className="govt-user-role">{user?.role === "m_admin" ? "M-Admin" : user?.role}</div>
            </div>
          </div>
          <button className="btn-secondary" onClick={() => logout()}>
            <LogOut size={14} />
            Sign out
          </button>
        </div>
      </header>

      {showCompletionBanner && reverifJob && (
        <div className="alert alert-success" style={{ margin: "10px 20px 0" }}>
          <CheckCircle2 size={15} />
          <span className="alert-body">
            Re-Resolution completed — {reverifJob.checked_count ?? 0} checked, {reverifJob.recovered_count ?? 0} recovered today
            {reverifJob.error_count ? `, ${reverifJob.error_count} failed` : ""}.
          </span>
          <span className="alert-actions">
            <button className="link-button" onClick={() => { setDismissedJobId(reverifJob.id); navigate("/reverification"); }}>
              See Results
            </button>
            <button className="icon-btn" onClick={() => setDismissedJobId(reverifJob.id)} title="Dismiss" aria-label="Dismiss">
              <XIcon size={13} />
            </button>
          </span>
        </div>
      )}

      <div className="govt-body">
        <aside className="app-sidebar">
          {NAV_GROUPS.map((group) => {
            const visibleItems = group.items.filter((item) => !item.roles || (user && item.roles.includes(user.role)));
            if (visibleItems.length === 0) return null; // e.g. the whole Admin group for an Analyst
            return (
              <div className="nav-section" key={group.title}>
                <div className="nav-section-title">{group.title}</div>
                {visibleItems.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    className={({ isActive }) => `nav-link${isActive ? " nav-link-active" : ""}`}
                  >
                    {item.icon}
                    <span className="nav-label">{item.label}</span>
                  </NavLink>
                ))}
              </div>
            );
          })}
        </aside>

        <main className="app-main">
          {/* Single, large, centered, non-interactive logo watermark --
              scoped to the main content area only (not the sidebar/header). */}
          <div className="background-logo" aria-hidden="true">
            <img src={logo} alt="" />
          </div>
          <div className="page-content">
            <ErrorBoundary key={location.pathname}>
              <Outlet />
            </ErrorBoundary>
          </div>
        </main>
      </div>

      <footer className="govt-footer">
        <span>Online Gaming Promotion &amp; Regulatory Assessment Tracking System (OG-PRATS) — Online Gaming Authority of India, Government of India</span>
        <span>© {new Date().getFullYear()}</span>
      </footer>
    </div>
  );
}
