/**
 * The shell: sign-in gate, then the console.
 *
 * The gate is a courtesy, not a boundary. Every screen behind it must still handle a 401 or a
 * 403 it did not expect, because the server re-reads the analyst on every request and can
 * refuse one at any moment — a deactivation lands mid-session, not at the next sign-in.
 */
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "@/lib/auth";
import { homeFor } from "@/lib/nav";
import { Login } from "@/pages/Login";
import { Seeds } from "@/pages/Seeds";
import { Analysts } from "@/pages/Analysts";
import { NothingPorted } from "@/pages/NothingPorted";
import { ReverseLookup } from "@/pages/ReverseLookup";
import { Fetch } from "@/pages/Fetch";
import { Dashboard } from "@/pages/Dashboard";
import { Investigation } from "@/pages/Investigation";
import { ControlCenter } from "@/pages/ControlCenter";
import { ApiReference } from "@/pages/ApiReference";
import { Labelling } from "@/pages/Labelling";
import { Complaints } from "@/pages/Complaints";
import { AppShell, Banner, ErrorBoundary, SpinnerIcon } from "@/components";

/** A screen this analyst may not use. Reachable by typing the URL, so it is answered here. */
function NotPermitted() {
  return (
    <Banner tone="error">
      You are not permitted to use this screen. If that is wrong, an administrator can change
      your role.
    </Banner>
  );
}

/**
 * A screen, behind its permission and behind an error boundary.
 *
 * The boundary is not belt and braces: React unmounts the entire tree on an uncaught render
 * error, so without one here a single bad field on one screen blanks the whole console —
 * including the navigation that would let somebody leave it.
 */
function Guarded({ action, label, children }: {
  action: string | null;
  label: string;
  children: React.ReactNode;
}) {
  const { can } = useAuth();
  if (action && !can(action)) return <NotPermitted />;
  return <ErrorBoundary what={label}>{children}</ErrorBoundary>;
}

export function App() {
  const { status, can } = useAuth();

  if (status === "checking") {
    // A returning browser may already hold a valid cookie. Showing the sign-in form first and
    // replacing it a moment later reads as having been signed out.
    return (
      <div className="flex min-h-screen items-center justify-center text-ink-faint">
        <SpinnerIcon size={18} />
      </div>
    );
  }
  if (status !== "signed-in") return <Login />;

  // The first ported screen this analyst may actually use. Null today for every ordinary
  // analyst, because both ported screens are admin screens — landing them on a refusal would
  // read as the new console being broken for them.
  const home = homeFor(can);

  return (
    <AppShell>
      <Routes>
        <Route
          path="/"
          element={home ? <Navigate to={home} replace /> : <NothingPorted />}
        />
        <Route
          path="/lookup"
          element={
            <Guarded action="website_reverse_lookup" label="Reverse Lookup">
              <ReverseLookup />
            </Guarded>
          }
        />
        <Route
          path="/dashboard"
          element={<Guarded action="view_dashboard" label="The Dashboard"><Dashboard /></Guarded>}
        />
        <Route
          path="/investigation"
          element={<Guarded action="view_investigation" label="Investigation"><Investigation /></Guarded>}
        />
        <Route path="/fetch" element={<Guarded action="crawl_request" label="The Fetch screen"><Fetch /></Guarded>} />
        <Route
          path="/complaints"
          element={<Guarded action="view_complaints" label="Complaints"><Complaints /></Guarded>}
        />
        <Route path="/seeds" element={<Guarded action="seed_add" label="Seeds"><Seeds /></Guarded>} />
        <Route
          path="/analysts"
          element={<Guarded action="analyst_manage" label="Analysts"><Analysts /></Guarded>}
        />
        <Route
          path="/control"
          element={<Guarded action="view_control_center" label="The Control Center"><ControlCenter /></Guarded>}
        />
        <Route
          path="/api-reference"
          element={<Guarded action={null} label="The API reference"><ApiReference /></Guarded>}
        />
        <Route
          path="/labelling"
          element={<Guarded action="channel_label" label="The labelling study"><Labelling /></Guarded>}
        />
        {/* Anything else is either a screen still served by Streamlit or a typo. */}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </AppShell>
  );
}
