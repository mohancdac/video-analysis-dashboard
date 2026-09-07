import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { setAccessToken, setOnAuthFailure, setRefreshHandler } from "../api/client";
import {
  clearStoredRefreshToken,
  getStoredRefreshToken,
  loginRequest,
  logoutRequest,
  refreshRequest,
  storeRefreshToken,
} from "./service";
import type { AuthUser } from "./types";

interface AuthContextValue {
  user: AuthUser | null;
  isAuthenticated: boolean;
  isLoading: boolean; // true only during the initial session-restore check
  login: (usernameOrEmail: string, password: string) => Promise<{ ok: true } | { ok: false; message: string }>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  // The actual silent-refresh implementation the api client's interceptor
  // calls on any 401. Returns the new access token, or null if the
  // refresh token itself is invalid/expired/revoked.
  async function performRefresh(): Promise<string | null> {
    const storedToken = getStoredRefreshToken();
    if (!storedToken) return null;

    try {
      const response = await refreshRequest(storedToken);
      setAccessToken(response.access_token);
      storeRefreshToken(response.refresh_token); // rotated -- always store the new one
      setUser(response.user); // role is re-read from the backend on every refresh, never trusted stale
      return response.access_token;
    } catch {
      clearStoredRefreshToken();
      setAccessToken(null);
      setUser(null);
      return null;
    }
  }

  useEffect(() => {
    setRefreshHandler(performRefresh);
    setOnAuthFailure(() => {
      setUser(null);
      setAccessToken(null);
      clearStoredRefreshToken();
    });

    // Restore session on first load -- the equivalent of the Streamlit
    // app's try_restore_session_from_cookie(), but as a normal one-time
    // effect instead of a rerun loop.
    performRefresh().finally(() => setIsLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function login(usernameOrEmail: string, password: string) {
    try {
      const response = await loginRequest(usernameOrEmail, password);
      setAccessToken(response.access_token);
      storeRefreshToken(response.refresh_token);
      setUser(response.user);
      return { ok: true as const };
    } catch (err) {
      const message = err instanceof Error ? err.message : "Login failed.";
      return { ok: false as const, message };
    }
  }

  async function logout() {
    const storedToken = getStoredRefreshToken();
    if (storedToken) {
      try {
        await logoutRequest(storedToken);
      } catch {
        // Best-effort server-side revocation -- still clear local state
        // even if this call fails (e.g. token already expired).
      }
    }
    clearStoredRefreshToken();
    setAccessToken(null);
    setUser(null);
  }

  return (
    <AuthContext.Provider value={{ user, isAuthenticated: !!user, isLoading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within an AuthProvider");
  return ctx;
}
