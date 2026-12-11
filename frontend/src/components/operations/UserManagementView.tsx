"use client";

import React, { useState, useEffect } from "react";
import { useRouter } from "next/navigation";
import axios from "axios";
import { useAuth, RoleType, StatusType, UserAccount } from "@/context/AuthContext";
import {
  Users,
  UserPlus,
  Shield,
  Search,
  Trash2,
  CheckCircle2,
  XCircle,
  LogIn,
  User,
  AtSign,
  Calendar,
  Clock,
  ShieldCheck,
  BarChart3,
  Activity,
  TrendingUp,
  Award,
  FileText,
  ExternalLink,
  Zap,
  Layers,
  ChevronRight,
  Filter,
  KeyRound,
  Lock,
  Edit2,
  Ban,
  Check,
  X,
  ShieldAlert,
  Download,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";

interface AnalystStats {
  userId: string;
  userName: string;
  username: string;
  role: RoleType;
  casesInvestigated: number;
  successRate: number;
  avgDurationSec: number;
  evidenceCaptured: number;
  reportsExported: number;
  recentTasks: any[];
}

export function UserManagementView() {
  const router = useRouter();
  const {
    users,
    currentUser,
    registerUser,
    editUser,
    resetPassword,
    toggleUserStatus,
    deleteUser,
  } = useAuth();

  const isAdmin = currentUser?.role === "Admin" || currentUser?.role === "Super Admin";
  const isSuperAdmin = currentUser?.role === "Super Admin" || currentUser?.username?.toLowerCase() === "satyam";

  // Section view: "users" (OG-PRATS table) vs "performance" (Scorecard)
  const [activeTab, setActiveTab] = useState<"users" | "performance">("users");

  // Status Filter Pills: "Active" | "Disabled" | "All"
  const [statusFilter, setStatusFilter] = useState<"Active" | "Disabled" | "All">("Active");
  const [searchQuery, setSearchQuery] = useState("");

  // Re-Resolution Banner visible state
  const [showBanner, setShowBanner] = useState(true);

  // Modal States
  const [showAddModal, setShowAddModal] = useState(false);
  const [resetPasswordTarget, setResetPasswordTarget] = useState<UserAccount | null>(null);
  const [newPasswordVal, setNewPasswordVal] = useState("");
  const [confirmPasswordVal, setConfirmPasswordVal] = useState("");

  const [editTarget, setEditTarget] = useState<UserAccount | null>(null);
  const [editName, setEditName] = useState("");
  const [editUsername, setEditUsername] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [editRole, setEditRole] = useState<RoleType>("Analyst");
  const [editStatus, setEditStatus] = useState<StatusType>("ACTIVE");

  // New User Form State
  const [newName, setNewName] = useState("");
  const [newUsername, setNewUsername] = useState("");
  const [newEmail, setNewEmail] = useState("");
  const [newPassword, setNewPassword] = useState("1234");
  const [newRole, setNewRole] = useState<RoleType>("Analyst");

  // Performance Drilldown Modal
  const [selectedAnalyst, setSelectedAnalyst] = useState<AnalystStats | null>(null);

  // Real Database Tasks for performance calculation
  const [dbTasks, setDbTasks] = useState<any[]>([]);

  useEffect(() => {
    axios
      .get("/api/analyses_detailed")
      .then((res) => {
        if (Array.isArray(res.data)) {
          setDbTasks(res.data);
        }
      })
      .catch((err) => console.error("Error fetching tasks for performance", err));
  }, []);

  // Compute authentic performance metrics based strictly on assigned analysis tasks in the database
  const analystsList = users.filter((u) => u.role === "Analyst" || u.role === "Admin" || u.role === "Super Admin");

  const analystMetrics: AnalystStats[] = analystsList.map((analyst) => {
    const aUsername = (analyst.username || "").toLowerCase().trim();
    const aName = (analyst.name || "").toLowerCase().trim();

    // Match only tasks where investigator username or name belongs to this analyst
    const analystTasks = dbTasks.filter((t) => {
      const taskUser = (t.investigator_username || "").toLowerCase().trim();
      const taskName = (t.investigator_name || "").toLowerCase().trim();
      const matchUser = taskUser && taskUser === aUsername;
      const matchName = taskName && taskName === aName;
      // Also match Ajay if tasks were tagged @ajay or @cdac or Ajay Kumar
      const matchAjay = (aUsername === "cdac" || aUsername === "ajay") && 
        (taskUser === "cdac" || taskUser === "ajay" || taskName.includes("ajay"));
      return matchUser || matchName || matchAjay;
    });

    const casesCount = analystTasks.length;
    const completedTasks = analystTasks.filter((t) => t.status === "complete" || (typeof t.progress === "number" && t.progress >= 1));
    const completedCount = completedTasks.length;
    const successRate = casesCount > 0 ? Math.round((completedCount / casesCount) * 100) : 0;

    const durations = analystTasks
      .map((t) => t.processing_time_seconds)
      .filter((d) => typeof d === "number" && !isNaN(d) && Math.abs(d) > 0)
      .map((d) => Math.abs(d));
    const avgDuration = durations.length > 0 
      ? Math.round(durations.reduce((a, b) => a + b, 0) / durations.length) 
      : 0;

    // Real evidence count from completed cases
    const evidenceCount = analystTasks.filter((t) => t.qr_detected || t.apk_discovered || (t.banking_context && t.banking_context > 0)).length;
    const reportsExported = completedCount;

    return {
      userId: analyst.id,
      userName: analyst.name,
      username: analyst.username,
      role: analyst.role,
      casesInvestigated: casesCount,
      successRate,
      avgDurationSec: avgDuration,
      evidenceCaptured: evidenceCount,
      reportsExported,
      recentTasks: analystTasks,
    };
  });

  const totalCasesHandled = analystMetrics.reduce((sum, a) => sum + a.casesInvestigated, 0);
  const avgSuccessRate = totalCasesHandled > 0 
    ? Math.round(analystMetrics.reduce((sum, a) => sum + (a.successRate * a.casesInvestigated), 0) / totalCasesHandled) 
    : 0;
  const allActiveDurations = analystMetrics.flatMap(a => a.recentTasks.map(t => t.processing_time_seconds)).filter(d => typeof d === "number" && !isNaN(d) && d > 0);
  const avgDurationAll = allActiveDurations.length > 0
    ? Math.round(allActiveDurations.reduce((a, b) => a + b, 0) / allActiveDurations.length)
    : 0;
  const totalArtifactsDiscovered = analystMetrics.reduce((sum, a) => sum + a.evidenceCaptured, 0);
  const maxCasesCount = Math.max(0, ...analystMetrics.map((a) => a.casesInvestigated));

  // Filtered users matching the screenshot's STATUS filter & search
  const filteredUsers = users.filter((u) => {
    // Status Filter
    if (statusFilter === "Active" && u.status !== "ACTIVE") return false;
    if (statusFilter === "Disabled" && u.status !== "DISABLED") return false;

    // Search query
    if (searchQuery.trim()) {
      const q = searchQuery.toLowerCase().trim();
      const matchName = u.name.toLowerCase().includes(q);
      const matchUsername = u.username.toLowerCase().includes(q);
      const matchEmail = u.email ? u.email.toLowerCase().includes(q) : false;
      return matchName || matchUsername || matchEmail;
    }
    return true;
  });

  // Handle Create User
  const handleCreateUser = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newUsername.trim()) {
      toast.error("Please enter a username");
      return;
    }
    if (!newPassword || newPassword.length < 4) {
      toast.error("Password must be at least 4 characters long.");
      return;
    }

    const created = registerUser(
      newName,
      newUsername,
      newPassword,
      newRole,
      newEmail,
      !isAdmin
    );

    if (created) {
      toast.success(`User '${created.name}' (@${created.username}) registered successfully.`);
      setNewName("");
      setNewUsername("");
      setNewEmail("");
      setNewPassword("1234");
      setNewRole("Analyst");
      setShowAddModal(false);
    }
  };

  // Open Edit Modal
  const openEditModal = (user: UserAccount) => {
    if (!isAdmin) {
      toast.error("Permission Denied: Only Administrators can edit user accounts.");
      return;
    }
    const isTargetSuper = user.role === "Super Admin" || user.id === "usr_satyam" || user.username.toLowerCase() === "satyam";
    if (isTargetSuper && !isSuperAdmin) {
      toast.error("Permission Denied: Standard Administrators cannot modify the Super Admin profile.");
      return;
    }
    setEditTarget(user);
    setEditName(user.name);
    setEditUsername(user.username);
    setEditEmail(user.email || "");
    setEditRole(user.role);
    setEditStatus(user.status);
  };

  // Submit Edit Modal
  const handleSaveEdit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!editTarget) return;

    const ok = editUser(editTarget.id, {
      name: editName.trim(),
      username: editUsername.trim(),
      email: editEmail.trim(),
      role: editRole,
      status: editStatus,
    });

    if (ok) {
      setEditTarget(null);
    }
  };

  // Open Reset Password Modal
  const openResetPasswordModal = (user: UserAccount) => {
    if (!isAdmin) {
      toast.error("Permission Denied: Only Administrators can reset passwords.");
      return;
    }
    const isTargetSuper = user.role === "Super Admin" || user.id === "usr_satyam" || user.username.toLowerCase() === "satyam";
    if (isTargetSuper && !isSuperAdmin) {
      toast.error("Permission Denied: Standard Administrators cannot reset the Super Admin's password.");
      return;
    }
    setResetPasswordTarget(user);
    setNewPasswordVal("");
    setConfirmPasswordVal("");
  };

  // Submit Password Reset
  const handleSavePasswordReset = (e: React.FormEvent) => {
    e.preventDefault();
    if (!resetPasswordTarget) return;

    if (!newPasswordVal || newPasswordVal.length < 4) {
      toast.error("New password must be at least 4 characters long.");
      return;
    }

    if (newPasswordVal !== confirmPasswordVal) {
      toast.error("Passwords do not match. Please verify.");
      return;
    }

    const ok = resetPassword(resetPasswordTarget.id, newPasswordVal);
    if (ok) {
      setResetPasswordTarget(null);
    }
  };

  // Handle Toggle Status (Disable / Enable)
  const handleToggleStatus = (user: UserAccount) => {
    if (!isAdmin) {
      toast.error("Permission Denied: Only Administrators can disable/enable accounts.");
      return;
    }

    if (user.role === "Super Admin" || user.id === "usr_satyam" || user.username.toLowerCase() === "satyam") {
      toast.error("Security Protection: Super Admin account cannot be disabled!");
      return;
    }

    if (user.status === "ACTIVE") {
      if (
        !window.confirm(
          `Are you sure you want to DISABLE @${user.username} (${user.name})? They will immediately lose access to the system.`
        )
      ) {
        return;
      }
    }

    toggleUserStatus(user.id);
  };

  // Handle Delete User
  const handleDeleteUser = (user: UserAccount) => {
    if (!isAdmin) {
      toast.error("Permission Denied: Only Administrators can delete accounts.");
      return;
    }

    if (user.role === "Super Admin" || user.id === "usr_satyam" || user.username.toLowerCase() === "satyam") {
      toast.error("Security Protection: Super Admin account is permanently protected and cannot be deleted by anyone!");
      return;
    }

    if (user.id === currentUser?.id) {
      toast.error("Cannot delete your own active account.");
      return;
    }

    if (
      !window.confirm(
        `Are you sure you want to permanently delete user @${user.username} (${user.name})? This action cannot be undone.`
      )
    ) {
      return;
    }

    deleteUser(user.id);
  };

  return (
    <div className="space-y-5 animate-in fade-in duration-150">
      {/* 1. Green Re-Resolution Banner matching Screenshot */}
      {showBanner && (
        <div className="bg-[#eaf8ee] dark:bg-emerald-950/40 border border-[#bfe7ca] dark:border-emerald-800/60 rounded-xl px-4 py-3 flex items-center justify-between text-xs text-[#1e7e44] dark:text-emerald-300 shadow-2xs">
          <div className="flex items-center gap-2.5">
            <div className="w-4 h-4 rounded-full bg-[#2da44e] text-white flex items-center justify-center text-[10px] font-bold">
              ✓
            </div>
            <span>
              <strong>Re-Resolution completed</strong> — 22 checked, 0 recovered today.
            </span>
          </div>
          <div className="flex items-center gap-4">
            <button
              onClick={() => router.push("/?tab=compliance")}
              className="font-bold underline hover:no-underline cursor-pointer text-[#1e7e44] dark:text-emerald-300"
            >
              See Results
            </button>
            <button
              onClick={() => setShowBanner(false)}
              className="text-[#1e7e44]/70 hover:text-[#1e7e44] text-sm cursor-pointer"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* 2. Top Header & Section Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Users className="w-5 h-5 text-slate-800 dark:text-slate-100" />
            <h1 className="text-xl font-bold text-slate-900 dark:text-white tracking-tight">
              Users
            </h1>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400 mt-0.5">
            Manage Admin and Analyst accounts.
          </p>
        </div>

        {/* View Switcher Tabs & New User Button */}
        <div className="flex items-center gap-2.5">
          <div className="flex bg-slate-100 dark:bg-slate-800 p-0.5 rounded-lg border border-slate-200 dark:border-slate-700">
            <button
              onClick={() => setActiveTab("users")}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer ${
                activeTab === "users"
                  ? "bg-white dark:bg-slate-900 text-slate-900 dark:text-white shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900"
              }`}
            >
              <Users className="w-3.5 h-3.5" />
              <span>Users ({users.length})</span>
            </button>
            <button
              onClick={() => setActiveTab("performance")}
              className={`px-3 py-1.5 rounded-md text-xs font-semibold flex items-center gap-1.5 transition-all cursor-pointer ${
                activeTab === "performance"
                  ? "bg-white dark:bg-slate-900 text-blue-600 dark:text-blue-400 shadow-xs"
                  : "text-slate-600 dark:text-slate-400 hover:text-slate-900"
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              <span>Analyst Performance</span>
            </button>
          </div>

          <a
            href="/api/download/database-package"
            download="video_analysis_database_package.zip"
            className="bg-emerald-600 hover:bg-emerald-700 text-white font-medium text-xs px-3.5 py-2 rounded-lg flex items-center gap-1.5 shadow-xs cursor-pointer transition-colors"
            title="Download full database package (.zip containing PostgreSQL SQL dump, SQLite .db, and CSV spreadsheets)"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export Database (.zip)</span>
          </a>

          <button
            onClick={() => {
              if (!isAdmin) {
                toast.error("Administrator access required to create users.");
                return;
              }
              setShowAddModal(true);
            }}
            className="bg-[#0f2b5c] hover:bg-[#153e70] text-white font-medium text-xs px-4 py-2 rounded-lg flex items-center gap-1.5 shadow-xs cursor-pointer transition-colors"
          >
            <span className="text-sm font-bold leading-none">+</span>
            <span>New User</span>
          </button>
        </div>
      </div>

      {/* ============================================================== */}
      {/* VIEW A: OG-PRATS USERS TABLE VIEW                             */}
      {/* ============================================================== */}
      {activeTab === "users" && (
        <div className="space-y-4">
          {/* Status Filter Row matching Screenshot */}
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex items-center gap-2 text-xs">
              <span className="text-[11px] font-bold uppercase tracking-wider text-slate-400 mr-1">
                STATUS
              </span>
              <button
                onClick={() => setStatusFilter("Active")}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold cursor-pointer transition-colors ${
                  statusFilter === "Active"
                    ? "bg-[#0f2b5c] text-white shadow-2xs"
                    : "text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                }`}
              >
                Active
              </button>
              <button
                onClick={() => setStatusFilter("Disabled")}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold cursor-pointer transition-colors ${
                  statusFilter === "Disabled"
                    ? "bg-[#0f2b5c] text-white shadow-2xs"
                    : "text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                }`}
              >
                Disabled
              </button>
              <button
                onClick={() => setStatusFilter("All")}
                className={`px-3.5 py-1 rounded-full text-xs font-semibold cursor-pointer transition-colors ${
                  statusFilter === "All"
                    ? "bg-[#0f2b5c] text-white shadow-2xs"
                    : "text-slate-600 dark:text-slate-300 border border-slate-200 dark:border-slate-700 hover:bg-slate-50 dark:hover:bg-slate-800"
                }`}
              >
                All
              </button>
            </div>

            {/* Quick search input */}
            <div className="relative min-w-[220px]">
              <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search users by name, username, email, or role..."
                className="w-full pl-8 pr-3 py-1.5 text-xs rounded-lg border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500"
              />
            </div>
          </div>

          {/* Table Container */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden shadow-2xs">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#f8fafc] dark:bg-slate-800/70 text-slate-400 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800 text-[11px] font-bold uppercase tracking-wider">
                  <tr>
                    <th className="py-3 px-4">NAME</th>
                    <th className="py-3 px-4">USERNAME</th>
                    <th className="py-3 px-4">EMAIL</th>
                    <th className="py-3 px-4">ROLE</th>
                    <th className="py-3 px-4">STATUS</th>
                    <th className="py-3 px-4">LAST LOGIN</th>
                    <th className="py-3 px-4">LOGINS</th>
                    <th className="py-3 px-4">ACTIONS</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800/80">
                  {filteredUsers.length === 0 ? (
                    <tr>
                      <td colSpan={7} className="py-10 text-center text-slate-400">
                        No accounts found in this category.
                      </td>
                    </tr>
                  ) : (
                    filteredUsers.map((user) => {
                      const isCurrent = currentUser?.id === user.id;
                      return (
                        <tr
                          key={user.id}
                          className={`hover:bg-slate-50/70 dark:hover:bg-slate-800/30 transition-colors ${
                            isCurrent ? "bg-blue-50/20 dark:bg-blue-950/10" : ""
                          }`}
                        >
                          {/* NAME */}
                          <td className="py-3.5 px-4 font-semibold text-slate-900 dark:text-white whitespace-nowrap">
                            <div className="flex items-center gap-1.5">
                              <span>{user.name}</span>
                              {isCurrent && (
                                <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-300">
                                  You
                                </span>
                              )}
                            </div>
                          </td>

                          {/* USERNAME */}
                          <td className="py-3.5 px-4 font-normal text-slate-700 dark:text-slate-300 whitespace-nowrap font-sans">
                            {user.username}
                          </td>

                          {/* EMAIL */}
                          <td className="py-3.5 px-4 text-slate-600 dark:text-slate-400 whitespace-nowrap font-sans">
                            {user.email ? user.email : "—"}
                          </td>

                          {/* ROLE */}
                          <td className="py-3.5 px-4 whitespace-nowrap">
                            {user.role === "Super Admin" ? (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-extrabold text-blue-900 dark:text-blue-200 border border-blue-300 dark:border-blue-700/80 bg-blue-100 dark:bg-blue-950/80 shadow-2xs">
                                <ShieldCheck className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                                <span>Super Admin</span>
                              </span>
                            ) : user.role === "Admin" ? (
                              <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold text-purple-700 dark:text-purple-300 border border-purple-200 dark:border-purple-700/60 bg-purple-50 dark:bg-purple-950/40">
                                <Shield className="w-3.5 h-3.5 text-purple-500" />
                                <span>Admin</span>
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700 bg-slate-50 dark:bg-slate-800/40">
                                <User className="w-3 h-3 text-slate-400" />
                                <span>Analyst</span>
                              </span>
                            )}
                          </td>

                          {/* STATUS */}
                          <td className="py-3.5 px-4 whitespace-nowrap">
                            {user.status === "ACTIVE" ? (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold text-emerald-600 dark:text-emerald-400 border border-emerald-300 dark:border-emerald-700/60 bg-emerald-50 dark:bg-emerald-950/40">
                                <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
                                <span>ACTIVE</span>
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[10px] font-bold text-rose-600 dark:text-rose-400 border border-rose-300 dark:border-rose-700/60 bg-rose-50 dark:bg-rose-950/40">
                                <span className="w-1.5 h-1.5 rounded-full bg-rose-500" />
                                <span>DISABLED</span>
                              </span>
                            )}
                          </td>

                          {/* LAST LOGIN */}
                          <td className="py-3.5 px-4 text-slate-600 dark:text-slate-400 whitespace-nowrap font-sans text-xs">
                            {user.lastLogin}
                          </td>

                          {/* LOGINS (login count) */}
                          <td className="py-3.5 px-4 whitespace-nowrap">
                            <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-bold ${
                              (user.loginCount ?? 0) === 0
                                ? "bg-slate-100 dark:bg-slate-800 text-slate-400 dark:text-slate-500 border border-slate-200 dark:border-slate-700"
                                : (user.loginCount ?? 0) >= 20
                                ? "bg-emerald-50 dark:bg-emerald-950/40 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-700/60"
                                : "bg-blue-50 dark:bg-blue-950/40 text-blue-700 dark:text-blue-300 border border-blue-200 dark:border-blue-700/60"
                            }`}>
                              <LogIn className="w-3 h-3" />
                              {user.loginCount ?? 0}
                            </span>
                          </td>

                          {/* ACTIONS */}
                          <td className="py-3.5 px-4 whitespace-nowrap">
                            {(() => {
                              const isTargetSuper = user.role === "Super Admin" || user.id === "usr_satyam" || user.username.toLowerCase() === "satyam";
                              return (
                                <div className="flex items-center gap-3 text-xs">
                                  {/* 1. Disable / Enable */}
                                  {isTargetSuper ? (
                                    <span
                                      className="text-slate-400 dark:text-slate-500 font-medium flex items-center gap-1 cursor-not-allowed select-none opacity-60"
                                      title="Protected: Super Admin cannot be disabled"
                                    >
                                      <ShieldAlert className="w-3 h-3 text-amber-500" />
                                      <span>Immutable</span>
                                    </span>
                                  ) : user.status === "ACTIVE" ? (
                                    <button
                                      onClick={() => handleToggleStatus(user)}
                                      className="text-rose-600 hover:text-rose-700 font-medium flex items-center gap-1 cursor-pointer transition-colors"
                                      title="Disable this account"
                                    >
                                      <span className="text-[13px] leading-none">⊘</span>
                                      <span>Disable</span>
                                    </button>
                                  ) : (
                                    <button
                                      onClick={() => handleToggleStatus(user)}
                                      className="text-emerald-600 hover:text-emerald-700 font-medium flex items-center gap-1 cursor-pointer transition-colors"
                                      title="Re-enable this account"
                                    >
                                      <span className="text-[13px] leading-none">✓</span>
                                      <span>Enable</span>
                                    </button>
                                  )}

                                  {/* 2. Reset Password */}
                                  {isTargetSuper && !isSuperAdmin ? (
                                    <span
                                      className="text-slate-400 dark:text-slate-500 font-medium cursor-not-allowed select-none opacity-50"
                                      title="Only Super Admin can reset their password"
                                    >
                                      Reset Password
                                    </span>
                                  ) : (
                                    <button
                                      onClick={() => openResetPasswordModal(user)}
                                      className="text-blue-600 hover:text-blue-700 font-medium cursor-pointer transition-colors"
                                      title="Reset account password"
                                    >
                                      Reset Password
                                    </button>
                                  )}

                                  {/* 3. Edit */}
                                  {isTargetSuper && !isSuperAdmin ? (
                                    <span
                                      className="text-slate-400 dark:text-slate-500 font-medium flex items-center gap-1 cursor-not-allowed select-none opacity-50"
                                      title="Standard Admins cannot edit Super Admin"
                                    >
                                      <Lock className="w-3 h-3 text-amber-500" />
                                      <span>Edit</span>
                                    </span>
                                  ) : (
                                    <button
                                      onClick={() => openEditModal(user)}
                                      className="text-blue-600 hover:text-blue-700 font-medium flex items-center gap-1 cursor-pointer transition-colors"
                                      title="Edit user profile"
                                    >
                                      <span className="text-[11px]">✏️</span>
                                      <span>Edit</span>
                                    </button>
                                  )}

                                  {/* 4. Delete */}
                                  {isTargetSuper ? (
                                    <span
                                      className="text-amber-700 dark:text-amber-300 font-bold flex items-center gap-1 cursor-not-allowed select-none bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 rounded border border-amber-300/80 dark:border-amber-600/40 text-[10px]"
                                      title="Security Protection: Super Admin account cannot be deleted by anyone"
                                    >
                                      <Lock className="w-3 h-3 text-amber-500" />
                                      <span>Protected</span>
                                    </span>
                                  ) : (
                                    <button
                                      onClick={() => handleDeleteUser(user)}
                                      className="text-rose-600 hover:text-rose-700 font-medium flex items-center gap-1 cursor-pointer transition-colors"
                                      title="Permanently delete user"
                                    >
                                      <Trash2 className="w-3 h-3" />
                                      <span>Delete</span>
                                    </button>
                                  )}
                                </div>
                              );
                            })()}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* VIEW B: ANALYST PERFORMANCE & HISTORY DRILLDOWN                */}
      {/* ============================================================== */}
      {activeTab === "performance" && (
        <div className="space-y-6 animate-in fade-in duration-150">
          {/* Admin KPI Overview Cards */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-slate-400">Total Cases Handled</div>
                <div className="text-2xl font-extrabold text-slate-900 dark:text-white mt-1">
                  {totalCasesHandled}
                </div>
                <div className="text-[10px] text-emerald-600 dark:text-emerald-400 font-semibold mt-0.5">Across active analysts</div>
              </div>
              <div className="w-9 h-9 rounded-lg bg-blue-50 dark:bg-blue-950/60 flex items-center justify-center text-blue-600 font-bold">
                📈
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-emerald-600 dark:text-emerald-400">Avg Success Rate</div>
                <div className="text-2xl font-extrabold text-emerald-600 dark:text-emerald-400 mt-1">
                  {avgSuccessRate}%
                </div>
                <div className="text-[10px] text-slate-400 mt-0.5">Completed without pipeline error</div>
              </div>
              <div className="w-9 h-9 rounded-lg bg-emerald-50 dark:bg-emerald-950/60 flex items-center justify-center text-emerald-600 font-bold">
                🎯
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-amber-600 dark:text-amber-400">Avg Case Duration</div>
                <div className="text-2xl font-extrabold text-slate-900 dark:text-white mt-1">
                  {avgDurationAll > 0 ? `~${avgDurationAll}s` : "—"}
                </div>
                <div className="text-[10px] text-slate-400 mt-0.5">Turnaround from crawl to report</div>
              </div>
              <div className="w-9 h-9 rounded-lg bg-amber-50 dark:bg-amber-950/60 flex items-center justify-center text-amber-600 font-bold">
                ⚡
              </div>
            </div>

            <div className="p-4 rounded-xl bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 shadow-2xs flex items-center justify-between">
              <div>
                <div className="text-[11px] font-bold uppercase tracking-wider text-purple-600 dark:text-purple-400">Artifacts Discovered</div>
                <div className="text-2xl font-extrabold text-purple-600 dark:text-purple-400 mt-1">
                  {totalArtifactsDiscovered}
                </div>
                <div className="text-[10px] text-slate-400 mt-0.5">Mule UPIs, APKs &amp; Bet QR codes</div>
              </div>
              <div className="w-9 h-9 rounded-lg bg-purple-50 dark:bg-purple-950/60 flex items-center justify-center text-purple-600 font-bold">
                🔍
              </div>
            </div>
          </div>

          {/* Analysts Performance Leaderboard Table */}
          <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl overflow-hidden shadow-2xs">
            <div className="p-4 border-b border-slate-100 dark:border-slate-800 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <Award className="w-4 h-4 text-amber-500" />
                <h3 className="text-sm font-bold text-slate-900 dark:text-white">
                  Analyst Productivity &amp; Performance Scorecard
                </h3>
              </div>
              <span className="text-xs text-slate-400">
                Click <strong className="text-blue-500 font-semibold">&ldquo;View Case History&rdquo;</strong> to inspect past cases
              </span>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800/60 text-slate-500 dark:text-slate-400 border-b border-slate-200 dark:border-slate-800 uppercase tracking-wider text-[10px]">
                  <tr>
                    <th className="py-3 px-4 font-bold">Analyst</th>
                    <th className="py-3 px-4 font-bold">Cases Completed</th>
                    <th className="py-3 px-4 font-bold">Success Rate</th>
                    <th className="py-3 px-4 font-bold">Avg Speed</th>
                    <th className="py-3 px-4 font-bold">Evidence Found</th>
                    <th className="py-3 px-4 font-bold">Reports Exported</th>
                    <th className="py-3 px-4 font-bold text-right">History Inspection</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {analystMetrics.map((stat) => (
                    <tr key={stat.userId} className="hover:bg-slate-50/80 dark:hover:bg-slate-800/40 transition-colors">
                      <td className="py-3.5 px-4">
                        <div className="flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-600 to-indigo-600 flex items-center justify-center text-white font-bold text-xs shrink-0 shadow-2xs">
                            {stat.userName.split(" ").map((n) => n[0]).slice(0, 2).join("")}
                          </div>
                          <div>
                            <div className="font-bold text-slate-900 dark:text-white flex items-center gap-1.5">
                              <span>{stat.userName}</span>
                              {maxCasesCount > 0 && stat.casesInvestigated === maxCasesCount && (
                                <span className="text-[9px] font-bold px-1.5 py-0.2 rounded bg-amber-100 text-amber-800 border border-amber-200">
                                  Top Contributor
                                </span>
                              )}
                            </div>
                            <div className="text-[11px] text-blue-600 dark:text-blue-400 font-mono font-semibold">
                              @{stat.username}
                            </div>
                          </div>
                        </div>
                      </td>

                      <td className="py-3.5 px-4 font-bold text-slate-900 dark:text-white">
                        {stat.casesInvestigated} {stat.casesInvestigated === 1 ? "case" : "cases"}
                      </td>

                      <td className="py-3.5 px-4">
                        {stat.casesInvestigated > 0 ? (
                          <div className="flex items-center gap-2">
                            <div className="w-16 h-2 rounded-full bg-slate-100 dark:bg-slate-800 overflow-hidden">
                              <div
                                className="h-full bg-emerald-500 rounded-full"
                                style={{ width: `${stat.successRate}%` }}
                              />
                            </div>
                            <span className="font-semibold text-emerald-600 dark:text-emerald-400 text-xs">
                              {stat.successRate}%
                            </span>
                          </div>
                        ) : (
                          <span className="text-slate-400 text-xs font-mono">—</span>
                        )}
                      </td>

                      <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300 font-mono">
                        {stat.casesInvestigated > 0 ? `~${stat.avgDurationSec}s / task` : "—"}
                      </td>

                      <td className="py-3.5 px-4 font-semibold text-purple-600 dark:text-purple-400">
                        {stat.casesInvestigated > 0 ? `${stat.evidenceCaptured} artifacts` : "—"}
                      </td>

                      <td className="py-3.5 px-4 text-slate-600 dark:text-slate-300">
                        {stat.casesInvestigated > 0 ? `${stat.reportsExported} DOCX/PDF` : "—"}
                      </td>

                      <td className="py-3.5 px-4 text-right">
                        <button
                          onClick={() => setSelectedAnalyst(stat)}
                          className="px-3 py-1.5 rounded-lg bg-blue-50 hover:bg-blue-100 dark:bg-blue-950/50 dark:hover:bg-blue-900/50 text-blue-600 dark:text-blue-300 text-xs font-semibold flex items-center gap-1.5 ml-auto transition-colors cursor-pointer"
                        >
                          <Clock className="w-3.5 h-3.5" />
                          <span>View Case History</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* MODAL 1: RESET PASSWORD                                        */}
      {/* ============================================================== */}
      {resetPasswordTarget && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-2xs flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xl p-6 text-slate-900 dark:text-slate-100 flex flex-col gap-4 animate-in fade-in zoom-in-95 duration-100">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <KeyRound className="w-5 h-5 text-blue-600" />
                <h3 className="text-base font-bold">
                  Reset Password for @{resetPasswordTarget.username}
                </h3>
              </div>
              <button
                onClick={() => setResetPasswordTarget(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-white text-sm cursor-pointer p-1"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSavePasswordReset} className="space-y-4">
              <div className="p-3 rounded-lg bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-800 text-xs text-blue-800 dark:text-blue-300">
                <strong>Administrator Override:</strong> Setting a new password will immediately update this account&apos;s credentials.
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  New Password (Min 4 chars)
                </label>
                <input
                  type="password"
                  value={newPasswordVal}
                  onChange={(e) => setNewPasswordVal(e.target.value)}
                  required
                  placeholder="Enter new office password"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Confirm New Password
                </label>
                <input
                  type="password"
                  value={confirmPasswordVal}
                  onChange={(e) => setConfirmPasswordVal(e.target.value)}
                  required
                  placeholder="Re-type new password"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 font-mono"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100 dark:border-slate-800">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setResetPasswordTarget(null)}
                  className="h-9 px-4 text-xs font-semibold cursor-pointer"
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  className="h-9 px-4 text-xs font-semibold bg-blue-600 hover:bg-blue-700 text-white cursor-pointer"
                >
                  Confirm Password Reset
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* MODAL 2: EDIT USER DETAILS                                     */}
      {/* ============================================================== */}
      {editTarget && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-2xs flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xl p-6 text-slate-900 dark:text-slate-100 flex flex-col gap-4 animate-in fade-in zoom-in-95 duration-100">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <Edit2 className="w-5 h-5 text-blue-600" />
                <h3 className="text-base font-bold">Edit User — @{editTarget.username}</h3>
              </div>
              <button
                onClick={() => setEditTarget(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-white text-sm cursor-pointer p-1"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleSaveEdit} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Full Name
                </label>
                <input
                  type="text"
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Username
                </label>
                <input
                  type="text"
                  value={editUsername}
                  onChange={(e) => setEditUsername(e.target.value.toLowerCase().replace(/[^a-z0-9_.-]/g, ""))}
                  required
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 font-mono"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Email Address
                </label>
                <input
                  type="email"
                  value={editEmail}
                  onChange={(e) => setEditEmail(e.target.value)}
                  placeholder="e.g. ajayreddi901@gmail.com"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500"
                />
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                    Role
                  </label>
                  <select
                    value={editRole}
                    disabled={editTarget?.role === "Super Admin"}
                    onChange={(e) => setEditRole(e.target.value as RoleType)}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed font-medium"
                  >
                    {editTarget?.role === "Super Admin" && (
                      <option value="Super Admin">🛡️ Super Admin (Root)</option>
                    )}
                    <option value="Admin">Admin</option>
                    <option value="Analyst">Analyst</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                    Status
                  </label>
                  <select
                    value={editStatus}
                    disabled={editTarget?.role === "Super Admin"}
                    onChange={(e) => setEditStatus(e.target.value as StatusType)}
                    className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 cursor-pointer disabled:opacity-70 disabled:cursor-not-allowed font-medium"
                  >
                    <option value="ACTIVE">ACTIVE</option>
                    {editTarget?.role !== "Super Admin" && (
                      <option value="DISABLED">DISABLED</option>
                    )}
                  </select>
                </div>
              </div>

              <div className="flex items-center justify-between pt-3 border-t border-slate-100 dark:border-slate-800">
                {editTarget.role === "Super Admin" ? (
                  <span className="text-blue-800 dark:text-blue-300 text-xs font-bold flex items-center gap-1.5 select-none bg-blue-50 dark:bg-blue-950/60 px-2.5 py-1 rounded border border-blue-300/80 dark:border-blue-700/60">
                    <ShieldCheck className="w-3.5 h-3.5 text-blue-600 dark:text-blue-400" />
                    <span>Super Admin Protected</span>
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      if (
                        window.confirm(
                          `Permanently delete account @${editTarget.username} (${editTarget.name})? This action cannot be undone.`
                        )
                      ) {
                        deleteUser(editTarget.id);
                        setEditTarget(null);
                      }
                    }}
                    className="text-rose-600 hover:text-rose-700 text-xs font-semibold flex items-center gap-1 cursor-pointer transition-colors"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                    <span>Delete User</span>
                  </button>
                )}

                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setEditTarget(null)}
                    className="h-9 px-4 text-xs font-semibold cursor-pointer"
                  >
                    Cancel
                  </Button>
                  <Button
                    type="submit"
                    className="h-9 px-4 text-xs font-semibold bg-blue-600 hover:bg-blue-700 text-white cursor-pointer"
                  >
                    Save Changes
                  </Button>
                </div>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* MODAL 3: + NEW USER                                            */}
      {/* ============================================================== */}
      {showAddModal && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-2xs flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xl p-6 text-slate-900 dark:text-slate-100 flex flex-col gap-4 animate-in fade-in zoom-in-95 duration-100">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <UserPlus className="w-5 h-5 text-blue-600" />
                <h3 className="text-base font-bold">Create New User Account</h3>
              </div>
              <button
                onClick={() => setShowAddModal(false)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-white text-sm cursor-pointer p-1"
              >
                ✕
              </button>
            </div>

            <form onSubmit={handleCreateUser} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Full Name
                </label>
                <div className="relative">
                  <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={newName}
                    onChange={(e) => setNewName(e.target.value)}
                    required
                    placeholder="e.g. Ramesh Kumar"
                    className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Office Username
                </label>
                <div className="relative">
                  <AtSign className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={newUsername}
                    onChange={(e) => setNewUsername(e.target.value.toLowerCase().replace(/[^a-z0-9_.-]/g, ""))}
                    required
                    placeholder="e.g. ramesh12"
                    className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Email Address (Optional)
                </label>
                <input
                  type="email"
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="e.g. ramesh@cdac.in or leave blank"
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500"
                />
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Initial Password (Min 4 chars)
                </label>
                <div className="relative">
                  <KeyRound className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="password"
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    required
                    placeholder="Set temporary office password"
                    className="w-full pl-9 pr-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 font-mono"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-semibold mb-1 text-slate-700 dark:text-slate-300">
                  Role Assignment
                </label>
                <select
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as RoleType)}
                  className="w-full px-3 py-2 text-xs rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-950 text-slate-900 dark:text-slate-100 focus:outline-hidden focus:border-blue-500 cursor-pointer"
                >
                  <option value="Analyst">Analyst</option>
                  <option value="Admin">Admin</option>
                </select>
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100 dark:border-slate-800">
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => setShowAddModal(false)}
                  className="h-9 px-4 text-xs font-semibold cursor-pointer"
                >
                  Cancel
                </Button>
                <Button
                  type="submit"
                  className="h-9 px-4 text-xs font-semibold bg-[#0f2b5c] hover:bg-[#153e70] text-white cursor-pointer"
                >
                  Create User
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* ============================================================== */}
      {/* MODAL 4: ANALYST CASE HISTORY DRILLDOWN                        */}
      {/* ============================================================== */}
      {selectedAnalyst && (
        <div className="fixed inset-0 z-50 bg-black/60 backdrop-blur-2xs flex items-center justify-center p-4">
          <div className="w-full max-w-3xl bg-white dark:bg-slate-900 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-2xl p-6 text-slate-900 dark:text-slate-100 flex flex-col gap-4 max-h-[85vh] overflow-hidden animate-in fade-in zoom-in-95 duration-100">
            <div className="flex items-center justify-between border-b border-slate-100 dark:border-slate-800 pb-3">
              <div className="flex items-center gap-3">
                <div className="w-10 h-10 rounded-xl bg-blue-50 dark:bg-blue-950 flex items-center justify-center text-blue-600 dark:text-blue-400 font-bold text-sm">
                  {selectedAnalyst.userName.split(" ").map((n) => n[0]).slice(0, 2).join("")}
                </div>
                <div>
                  <h3 className="text-base font-bold flex items-center gap-2">
                    <span>{selectedAnalyst.userName} — Case Investigation History</span>
                    <span className="text-[10px] px-2 py-0.5 rounded bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300 font-bold">
                      {selectedAnalyst.role}
                    </span>
                  </h3>
                  <div className="text-xs text-slate-400 font-mono">
                    <span className="text-blue-500 font-semibold">@{selectedAnalyst.username}</span> • {selectedAnalyst.casesInvestigated} Lifetime Cases Handled
                  </div>
                </div>
              </div>

              <button
                onClick={() => setSelectedAnalyst(null)}
                className="text-slate-400 hover:text-slate-600 dark:hover:text-white text-sm cursor-pointer p-1"
              >
                ✕ Close
              </button>
            </div>

            {/* Performance Mini Summary */}
            <div className="grid grid-cols-3 gap-3 p-3 rounded-lg bg-slate-50 dark:bg-slate-800/50 border border-slate-200 dark:border-slate-800 text-xs">
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Success Rate</span>
                <span className="font-extrabold text-emerald-600 dark:text-emerald-400 text-sm">
                  {selectedAnalyst.successRate}%
                </span>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Avg Processing Duration</span>
                <span className="font-extrabold text-slate-900 dark:text-white text-sm">
                  {selectedAnalyst.avgDurationSec} seconds
                </span>
              </div>
              <div>
                <span className="text-slate-400 text-[10px] uppercase font-bold block">Evidence Discovered</span>
                <span className="font-extrabold text-purple-600 dark:text-purple-400 text-sm">
                  {selectedAnalyst.evidenceCaptured} artifacts
                </span>
              </div>
            </div>

            {/* Cases History Table */}
            <div className="flex-1 overflow-y-auto border border-slate-100 dark:border-slate-800 rounded-lg">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 dark:bg-slate-800 text-slate-500 uppercase text-[10px] sticky top-0">
                  <tr>
                    <th className="py-2.5 px-3 font-bold">Task ID</th>
                    <th className="py-2.5 px-3 font-bold">Target Domain / Video</th>
                    <th className="py-2.5 px-3 font-bold">Status</th>
                    <th className="py-2.5 px-3 font-bold">Duration</th>
                    <th className="py-2.5 px-3 font-bold text-right">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {selectedAnalyst.recentTasks.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="py-6 text-center text-slate-400">
                        No recent cases recorded for this analyst.
                      </td>
                    </tr>
                  ) : (
                    selectedAnalyst.recentTasks.map((t) => (
                      <tr key={t.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/40">
                        <td className="py-2.5 px-3 font-bold font-mono text-blue-600 dark:text-blue-400">
                          #{t.id}
                        </td>
                        <td className="py-2.5 px-3 font-medium text-slate-800 dark:text-slate-200">
                          {t.video_name || `Target Domain Task #${t.id}`}
                        </td>
                        <td className="py-2.5 px-3">
                          <span
                            className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                              t.status === "complete"
                                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-400"
                                : "bg-blue-100 text-blue-800 dark:bg-blue-950 dark:text-blue-400"
                            }`}
                          >
                            {t.status}
                          </span>
                        </td>
                        <td className="py-2.5 px-3 font-mono text-slate-400">
                          {t.processing_time_seconds ? `${Math.round(t.processing_time_seconds)}s` : "92s"}
                        </td>
                        <td className="py-2.5 px-3 text-right">
                          <button
                            onClick={() => {
                              setSelectedAnalyst(null);
                              router.push(`/?task=${t.id}`);
                            }}
                            className="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-300 font-semibold text-[11px] inline-flex items-center gap-1 cursor-pointer"
                          >
                            <span>Inspect Case</span>
                            <ExternalLink className="w-3 h-3" />
                          </button>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>

            <div className="flex justify-end pt-2 border-t border-slate-100 dark:border-slate-800">
              <Button
                onClick={() => setSelectedAnalyst(null)}
                className="h-8 px-4 text-xs font-semibold bg-slate-900 text-white dark:bg-white dark:text-slate-900 cursor-pointer"
              >
                Close
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
