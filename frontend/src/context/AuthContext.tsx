"use client";

import React, { createContext, useContext, useState, useEffect, useCallback } from "react";
import axios from "axios";
import { toast } from "sonner";

export type RoleType = "Super Admin" | "Admin" | "Analyst";
export type StatusType = "ACTIVE" | "DISABLED";

export interface UserAccount {
  id: string;
  name: string;
  username: string; // e.g. "satyam", "cdac", "ajay"
  email?: string;
  password?: string;
  role: RoleType;
  status: StatusType;
  joinedDate: string;
  lastLogin: string;
  loginCount?: number;
}

// Default Seed Team Members matching the OG-PRATS production system
const DEFAULT_USERS: UserAccount[] = [
  {
    id: "usr_satyam",
    name: "Satyam",
    username: "satyam",
    email: "",
    password: "satyam123",
    role: "Super Admin",
    status: "ACTIVE",
    joinedDate: "2026-01-10",
    lastLogin: "23/10/2026, 10:55:45 AM",
  },
  {
    id: "usr_ajay_madmin",
    name: "Ajay",
    username: "cdac",
    email: "ajayreddi901@gmail.com",
    password: "ajay123",
    role: "Admin",
    status: "ACTIVE",
    joinedDate: "2025-11-01",
    lastLogin: "22/10/2026, 5:35:52 PM",
  },
  {
    id: "usr_ajay_kumar",
    name: "Ajay Kumar",
    username: "ajay",
    email: "",
    password: "ajay123",
    role: "Analyst",
    status: "ACTIVE",
    joinedDate: "2026-02-14",
    lastLogin: "23/10/2026, 10:48:26 AM",
  },
  {
    id: "usr_akshata",
    name: "Akshata",
    username: "Akshata12",
    email: "",
    password: "akshata123",
    role: "Analyst",
    status: "ACTIVE",
    joinedDate: "2026-02-20",
    lastLogin: "23/10/2026, 9:06:29 AM",
  },
];

interface AuthContextType {
  currentUser: UserAccount | null;
  users: UserAccount[];
  isAuthenticated: boolean;
  isLoaded: boolean;
  login: (username: string, password?: string) => boolean;
  logout: (reason?: string) => void;
  switchUser: (id: string, bypassAuth?: boolean) => boolean;
  registerUser: (
    name: string,
    username: string,
    password: string,
    role: RoleType,
    emailOrSelf?: string | boolean,
    isSelfRegistrationArg?: boolean
  ) => UserAccount | null;
  editUser: (id: string, updates: Partial<UserAccount>) => boolean;
  updateUserRole: (id: string, newRole: RoleType) => boolean;
  resetPassword: (id: string, newPasswordInput: string) => boolean;
  deleteUser: (id: string) => boolean;
  toggleUserStatus: (id: string) => void;
}

const AuthContext = createContext<AuthContextType>({
  currentUser: null,
  users: DEFAULT_USERS,
  isAuthenticated: false,
  isLoaded: false,
  login: () => false,
  logout: () => { },
  switchUser: () => false,
  registerUser: () => null,
  editUser: () => false,
  updateUserRole: () => false,
  resetPassword: () => false,
  deleteUser: () => false,
  toggleUserStatus: () => { },
});

const USERS_STORAGE_KEY = "video_intel_dashboard_users_v10";
const CURRENT_USER_KEY = "video_intel_dashboard_current_user_v10";
const SESSION_EXPIRY_KEY = "video_intel_dashboard_session_expiry_v10";
export const SESSION_DURATION_MS = 2 * 60 * 60 * 1000; // 2-Hour Session Timeout

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [isLoaded, setIsLoaded] = useState(false);
  const [users, setUsers] = useState<UserAccount[]>(DEFAULT_USERS);
  const [currentUser, setCurrentUser] = useState<UserAccount | null>(null);

  // Security: Rate limiting / Brute-force protection tracker
  const [failedAttempts, setFailedAttempts] = useState<Record<string, { count: number; lockUntil: number }>>({});

  const logout = useCallback((reason?: string) => {
    setCurrentUser(null);
    if (typeof window !== "undefined") {
      localStorage.removeItem(CURRENT_USER_KEY);
      localStorage.removeItem(SESSION_EXPIRY_KEY);
    }
    if (reason) {
      toast.error(reason);
    }
  }, []);

  // 1. Initial load from client localStorage with 2-hour session timeout validation
  useEffect(() => {
    if (typeof window !== "undefined") {
      try {
        const savedUsers = localStorage.getItem(USERS_STORAGE_KEY);
        if (savedUsers) {
          const parsed = JSON.parse(savedUsers);
          if (Array.isArray(parsed) && parsed.length > 0 && parsed.some((u) => u.username === "satyam")) {
            setUsers(parsed);
          }
        }

        const savedExpiry = localStorage.getItem(SESSION_EXPIRY_KEY);
        const savedCurrent = localStorage.getItem(CURRENT_USER_KEY);
        if (savedCurrent) {
          const expiryNum = savedExpiry ? parseInt(savedExpiry, 10) : 0;
          if (expiryNum > 0 && Date.now() >= expiryNum) {
            localStorage.removeItem(CURRENT_USER_KEY);
            localStorage.removeItem(SESSION_EXPIRY_KEY);
            toast.error("Session expired after 2 hours. Please sign in again.");
          } else {
            const parsedCurrent = JSON.parse(savedCurrent);
            if (parsedCurrent && parsedCurrent.username) {
              setCurrentUser(parsedCurrent);
              if (!expiryNum) {
                localStorage.setItem(SESSION_EXPIRY_KEY, (Date.now() + SESSION_DURATION_MS).toString());
              }
            }
          }
        }
      } catch {
        // ignore
      } finally {
        setIsLoaded(true);
      }
    } else {
      setIsLoaded(true);
    }
  }, []);

  // 2. 🔄 Sync with backend database on load
  useEffect(() => {
    axios
      .get("/api/users")
      .then((res) => {
        if (Array.isArray(res.data) && res.data.length > 0) {
          setUsers(res.data);
          // If a user is already logged in, sync with their latest DB record
          setCurrentUser((prev) => {
            if (!prev) return null; // NEVER auto-login someone who hasn't logged in!
            const updated = res.data.find((u: UserAccount) => u.id === prev.id || u.username === prev.username);
            if (!updated || updated.status === "DISABLED") {
              return null;
            }
            return updated;
          });
        }
      })
      .catch((err) => {
        console.warn("Backend user sync offline, relying on cached store:", err.message);
      });
  }, []);

  // Sync users to localStorage cache
  useEffect(() => {
    if (typeof window !== "undefined" && isLoaded) {
      localStorage.setItem(USERS_STORAGE_KEY, JSON.stringify(users));
    }
  }, [users, isLoaded]);

  // Sync current user to localStorage cache
  useEffect(() => {
    if (typeof window !== "undefined" && isLoaded) {
      if (currentUser) {
        localStorage.setItem(CURRENT_USER_KEY, JSON.stringify(currentUser));
      } else {
        localStorage.removeItem(CURRENT_USER_KEY);
        localStorage.removeItem(SESSION_EXPIRY_KEY);
      }
    }
  }, [currentUser, isLoaded]);

  // ⏱️ 2-Hour Session Expiry & Inactivity Heartbeat
  useEffect(() => {
    if (!currentUser || typeof window === "undefined") return;

    const checkSession = () => {
      const savedExpiry = localStorage.getItem(SESSION_EXPIRY_KEY);
      if (savedExpiry) {
        const expiry = parseInt(savedExpiry, 10);
        if (Date.now() >= expiry) {
          logout("Session expired (2-hour limit reached). Please sign in again.");
        }
      }
    };

    // Periodic check every 15 seconds
    const interval = setInterval(checkSession, 15000);

    // Keep session alive on active interaction (throttled to at most once every 2 minutes)
    let lastExtend = Date.now();
    const extendSession = () => {
      const now = Date.now();
      if (now - lastExtend > 2 * 60 * 1000) {
        lastExtend = now;
        localStorage.setItem(SESSION_EXPIRY_KEY, (now + SESSION_DURATION_MS).toString());
      }
    };

    const handleVisibility = () => {
      if (document.visibilityState === "visible") {
        checkSession();
      }
    };

    window.addEventListener("mousemove", extendSession, { passive: true });
    window.addEventListener("keydown", extendSession, { passive: true });
    window.addEventListener("click", extendSession, { passive: true });
    window.addEventListener("scroll", extendSession, { passive: true });
    window.addEventListener("visibilitychange", handleVisibility);
    window.addEventListener("focus", handleVisibility);

    return () => {
      clearInterval(interval);
      window.removeEventListener("mousemove", extendSession);
      window.removeEventListener("keydown", extendSession);
      window.removeEventListener("click", extendSession);
      window.removeEventListener("scroll", extendSession);
      window.removeEventListener("visibilitychange", handleVisibility);
      window.removeEventListener("focus", handleVisibility);
    };
  }, [currentUser, logout]);

  const cleanUsername = (raw: string) => {
    return raw.trim().replace(/[^a-zA-Z0-9_.-]/g, "");
  };

  const login = (usernameInput: string, passwordInput?: string): boolean => {
    const raw = usernameInput.trim();
    if (!raw) {
      toast.error("Please enter your office username.");
      return false;
    }

    const key = raw.toLowerCase();
    const nowMs = Date.now();

    // 🛡️ Security Check 1: Brute Force Lockout
    if (failedAttempts[key] && failedAttempts[key].lockUntil > nowMs) {
      const waitSec = Math.ceil((failedAttempts[key].lockUntil - nowMs) / 1000);
      toast.error(`Security Lockout: Too many failed attempts. Try again in ${waitSec}s.`);
      return false;
    }

    const existing = users.find(
      (u) => u.username.toLowerCase() === key
    );

    if (!existing) {
      toast.error(`User '${raw}' not found in system registry.`);
      return false;
    }

    // 🛡️ Security Check 2: Account Status
    if (existing.status === "DISABLED") {
      toast.error(`Access Denied: Account '${existing.username}' is DISABLED by Administrator.`);
      return false;
    }

    // 🛡️ Security Check 3: Mandatory Password Verification
    if (existing.password) {
      if (!passwordInput || !passwordInput.trim()) {
        toast.error("Password is required to sign in.");
        return false;
      }

      if (existing.password !== passwordInput.trim()) {
        const prev = failedAttempts[key] || { count: 0, lockUntil: 0 };
        const newCount = prev.count + 1;
        let lockUntil = 0;
        if (newCount >= 5) {
          lockUntil = nowMs + 60 * 1000; // 60-second cooldown
          toast.error("Security Alert: 5 failed login attempts. Account locked for 60 seconds.");
        } else {
          toast.error(`Invalid password. (${5 - newCount} attempts remaining)`);
        }
        setFailedAttempts((prevMap) => ({
          ...prevMap,
          [key]: { count: newCount, lockUntil },
        }));
        return false;
      }
    }

    // Reset failed attempts counter
    setFailedAttempts((prevMap) => {
      const next = { ...prevMap };
      delete next[key];
      return next;
    });

    const now = new Date();
    const formattedDate = `${now.toLocaleDateString("en-GB")}, ${now.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true })}`;
    const updated = { ...existing, lastLogin: formattedDate };
    setCurrentUser(updated);
    setUsers((prev) => prev.map((u) => (u.id === existing.id ? updated : u)));

    // Establish 2-Hour Session Expiry
    if (typeof window !== "undefined") {
      localStorage.setItem(SESSION_EXPIRY_KEY, (Date.now() + SESSION_DURATION_MS).toString());
    }

    // Sync last login to backend
    axios.post("/api/users/login", { username: raw, password: passwordInput }).catch(() => { });
    return true;
  };

  const switchUser = (id: string, bypassAuth: boolean = false): boolean => {
    const target = users.find((u) => u.id === id);
    if (!target) return false;

    if (target.status === "DISABLED") {
      toast.error(`Cannot switch to disabled account '${target.username}'`);
      return false;
    }

    const now = new Date();
    const formattedDate = `${now.toLocaleDateString("en-GB")}, ${now.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit", hour12: true })}`;
    const updated = { ...target, lastLogin: formattedDate };
    setCurrentUser(updated);
    setUsers((prev) => prev.map((u) => (u.id === id ? updated : u)));

    // Reset 2-Hour Session Expiry for switched user
    if (typeof window !== "undefined") {
      localStorage.setItem(SESSION_EXPIRY_KEY, (Date.now() + SESSION_DURATION_MS).toString());
    }

    return true;
  };

  const registerUser = (
    name: string,
    rawUsername: string,
    passwordInput: string,
    role: RoleType,
    emailOrSelf?: string | boolean,
    isSelfRegistrationArg?: boolean
  ): UserAccount | null => {
    let email = "";
    if (typeof emailOrSelf === "string") {
      email = emailOrSelf;
    }

    const clean = cleanUsername(rawUsername);
    if (!clean || clean.length < 2) {
      toast.error("Username must be at least 2 alphanumeric characters.");
      return null;
    }

    if (!passwordInput || passwordInput.trim().length < 4) {
      toast.error("Password must be at least 4 characters long.");
      return null;
    }

    const isDuplicate = users.some(
      (u) => u.username.toLowerCase() === clean.toLowerCase()
    );
    if (isDuplicate) {
      toast.error(`Username '${clean}' is already registered in the system.`);
      return null;
    }

    const cleanName = name.trim().replace(/[<>]/g, "") || clean;
    const today = new Date().toISOString().split("T")[0];

    // 🛡️ Security Enforcement: Prevent unauthorized privilege escalation
    // Public self-registration (or registration by non-admins) is strictly locked to "Analyst".
    // Only existing Admins can provision Admin roles.
    const callerIsAdmin = currentUser?.role === "Admin";
    let assignedRole: RoleType = "Analyst";
    if (callerIsAdmin && !isSelfRegistrationArg) {
      assignedRole = role === "Admin" ? "Admin" : "Analyst";
    } else {
      assignedRole = "Analyst";
    }

    const newUser: UserAccount = {
      id: `usr_${Date.now().toString(36)}`,
      name: cleanName,
      username: clean,
      email: email.trim() || "",
      password: passwordInput.trim(),
      role: assignedRole,
      status: "ACTIVE",
      joinedDate: today,
      lastLogin: "Never",
    };

    // Optimistic local state update
    setUsers((prev) => [newUser, ...prev]);

    // 🔄 Sync new user directly to database
    axios
      .post("/api/users", {
        name: cleanName,
        username: clean,
        password: passwordInput.trim(),
        role: assignedRole,
        email: email.trim() || "",
      })
      .then((res) => {
        if (res.data?.id) {
          setUsers((prev) => prev.map((u) => (u.username === clean ? { ...u, id: res.data.id } : u)));
        }
      })
      .catch((err) => {
        console.error("Backend user creation failed, retained in local cache:", err);
      });

    return newUser;
  };

  const editUser = (id: string, updates: Partial<UserAccount>): boolean => {
    const target = users.find((u) => u.id === id);
    if (!target) return false;

    // 🛡️ Super Admin Protection: Cannot be demoted or disabled
    if (target.role === "Super Admin" || target.id === "usr_satyam" || target.username.toLowerCase() === "satyam") {
      if (updates.role && updates.role !== "Super Admin") {
        toast.error("Security Protection: Super Admin role cannot be demoted!");
        return false;
      }
      if (updates.status && updates.status !== "ACTIVE") {
        toast.error("Security Protection: Super Admin account cannot be deactivated!");
        return false;
      }
    }

    setUsers((prev) =>
      prev.map((u) => (u.id === id ? { ...u, ...updates } : u))
    );

    if (currentUser?.id === id) {
      setCurrentUser((prev) => (prev ? { ...prev, ...updates } : null));
    }

    // 🔄 Sync edits to database
    axios
      .put(`/api/users/${id}`, {
        name: updates.name,
        username: updates.username,
        email: updates.email,
        role: updates.role,
        status: updates.status,
      })
      .catch((err) => {
        console.error("Failed to sync edit to database:", err);
      });

    toast.success("User account updated successfully.");
    return true;
  };

  const updateUserRole = (id: string, newRole: RoleType): boolean => {
    return editUser(id, { role: newRole });
  };

  const resetPassword = (id: string, newPasswordInput: string): boolean => {
    if (!newPasswordInput || newPasswordInput.trim().length < 4) {
      toast.error("New password must be at least 4 characters long.");
      return false;
    }

    const cleanPass = newPasswordInput.trim();
    const target = users.find((u) => u.id === id);
    if (!target) return false;

    setUsers((prev) =>
      prev.map((u) => (u.id === id ? { ...u, password: cleanPass } : u))
    );

    if (currentUser?.id === id) {
      setCurrentUser((prev) => (prev ? { ...prev, password: cleanPass } : null));
    }

    // 🔄 Sync password reset to database
    axios
      .post(`/api/users/${id}/reset-password`, { new_password: cleanPass })
      .then(() => {
        toast.success(`Password successfully reset for @${target.username}.`);
      })
      .catch((err) => {
        console.error("Failed to sync password reset to database:", err);
        toast.success(`Password updated locally for @${target.username}.`);
      });

    return true;
  };

  const toggleUserStatus = (id: string) => {
    const target = users.find((u) => u.id === id);
    if (!target) return;

    // 🛡️ Super Admin Protection: Cannot be disabled
    if (target.role === "Super Admin" || target.id === "usr_satyam" || target.username.toLowerCase() === "satyam") {
      toast.error("Security Protection: Super Admin account cannot be disabled!");
      return;
    }

    // Safety lock: Cannot disable the last active Admin
    if (target.role === "Admin" && target.status === "ACTIVE") {
      const activeAdminCount = users.filter(
        (u) => (u.role === "Admin" || u.role === "Super Admin") && u.status === "ACTIVE"
      ).length;
      if (activeAdminCount <= 1) {
        toast.error("Security Protection: Cannot disable the last remaining Administrator!");
        return;
      }
    }

    const nextStatus: StatusType = target.status === "ACTIVE" ? "DISABLED" : "ACTIVE";
    setUsers((prev) =>
      prev.map((u) => (u.id === id ? { ...u, status: nextStatus } : u))
    );

    // If active user disabled their own account, force logout
    if (currentUser?.id === id && nextStatus === "DISABLED") {
      setCurrentUser(null);
      toast.error("Your account has been DISABLED. Session terminated.");
    }

    // 🔄 Sync status toggle to database
    axios.post(`/api/users/${id}/toggle-status`).catch((err) => {
      console.error("Failed to sync status toggle to database:", err);
    });

    toast.success(
      nextStatus === "ACTIVE"
        ? `Account '${target.username}' is now ACTIVE`
        : `Account '${target.username}' has been DISABLED`
    );
  };

  const deleteUser = (id: string): boolean => {
    const target = users.find((u) => u.id === id);
    if (!target) return false;

    // 🛡️ Super Admin Protection: Cannot be deleted by anyone
    if (target.role === "Super Admin" || target.id === "usr_satyam" || target.username.toLowerCase() === "satyam") {
      toast.error("Security Protection: Super Admin account cannot be deleted by anyone!");
      return false;
    }

    if (target.role === "Admin") {
      const adminCount = users.filter((u) => u.role === "Admin" || u.role === "Super Admin").length;
      if (adminCount <= 1) {
        toast.error("Security Protection: Cannot delete the last remaining Administrator!");
        return false;
      }
    }

    setUsers((prev) => prev.filter((u) => u.id !== id));
    if (currentUser?.id === id) {
      const remaining = users.filter((u) => u.id !== id);
      setCurrentUser(remaining.length > 0 ? remaining[0] : null);
    }

    // 🔄 Sync delete to database
    axios.delete(`/api/users/${id}`).catch((err) => {
      console.error("Failed to sync delete to database:", err);
    });

    toast.success(`Account @${target.username} has been removed.`);
    return true;
  };

  return (
    <AuthContext.Provider
      value={{
        currentUser,
        users,
        isAuthenticated: !!currentUser,
        isLoaded,
        login,
        logout,
        switchUser,
        registerUser,
        editUser,
        updateUserRole,
        resetPassword,
        toggleUserStatus,
        deleteUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
