/**
 * Who is signed in, for the whole app.
 *
 * The session lives in an HttpOnly cookie, so this holds no token — it holds the answer to
 * "who does the server say I am", refreshed from `/api/auth/me`. That is deliberate: the
 * server re-reads the analyst on every request, so a deactivation takes effect on the next
 * call rather than whenever this app happens to reload.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { ApiError, auth, type Principal } from "./api";

type Status = "checking" | "signed-in" | "signed-out";

interface AuthState {
  status: Status;
  principal: Principal | null;
  signIn(username: string, password: string): Promise<void>;
  signOut(): Promise<void>;
  /** Whether the signed-in analyst may do this. Never the enforcement point; the API is. */
  can(action: string): boolean;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Status>("checking");
  const [principal, setPrincipal] = useState<Principal | null>(null);

  // On load, ask the server rather than trusting anything stored here. A cookie that has gone
  // idle, been revoked, or belongs to a deactivated account looks identical from in here.
  useEffect(() => {
    let cancelled = false;
    auth
      .me()
      .then((me) => {
        if (cancelled) return;
        setPrincipal(me);
        setStatus("signed-in");
      })
      .catch(() => {
        if (cancelled) return;
        setPrincipal(null);
        setStatus("signed-out");
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const signIn = useCallback(async (username: string, password: string) => {
    const me = await auth.signIn(username, password);
    setPrincipal(me);
    setStatus("signed-in");
  }, []);

  const signOut = useCallback(async () => {
    try {
      await auth.signOut();
    } catch (error) {
      // A session already gone is the ordinary case, not a failure: it is exactly the cookie
      // most worth discarding. Anything else is still not a reason to keep somebody signed in
      // on this screen when they have asked not to be.
      if (!(error instanceof ApiError)) throw error;
    }
    setPrincipal(null);
    setStatus("signed-out");
  }, []);

  const value = useMemo<AuthState>(
    () => ({
      status,
      principal,
      signIn,
      signOut,
      can: (action: string) => principal?.allowed_actions.includes(action) ?? false,
    }),
    [status, principal, signIn, signOut],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthState {
  const value = useContext(Ctx);
  if (!value) throw new Error("useAuth must be used inside <AuthProvider>");
  return value;
}
