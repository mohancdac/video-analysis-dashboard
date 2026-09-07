import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider } from "./auth/AuthContext";
import ProtectedRoute from "./auth/ProtectedRoute";
import AppShell from "./components/AppShell";
import LoginPage from "./pages/LoginPage";
import DashboardPage from "./pages/DashboardPage";
import ComplaintsPage from "./pages/ComplaintsPage";
import ComplaintDetailsPage from "./pages/ComplaintDetailsPage";
import NotificationsPage from "./pages/NotificationsPage";
import ReverificationPage from "./pages/ReverificationPage";
import DailyReportsPage from "./pages/DailyReportsPage";
import ReportIntelligencePage from "./pages/ReportIntelligencePage";
import ExportPage from "./pages/ExportPage";
import UsersPage from "./pages/UsersPage";
import PlatformWorkItemsPage from "./pages/PlatformWorkItemsPage";
import SearchResultsPage from "./pages/SearchResultsPage";
import NewComplaintPage from "./pages/NewComplaintPage";
import MyWorkPage from "./pages/MyWorkPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false, // avoid the Streamlit-style "everything refetches constantly" problem
    },
  },
});

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AuthProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />

            <Route
              element={
                <ProtectedRoute>
                  <AppShell />
                </ProtectedRoute>
              }
            >
              <Route
                path="/dashboard"
                element={
                  <ProtectedRoute allowedRoles={["admin", "m_admin"]}>
                    <DashboardPage />
                  </ProtectedRoute>
                }
              />
              <Route path="/complaints" element={<ComplaintsPage />} />
              <Route path="/my-work" element={<MyWorkPage />} />
              <Route
                path="/complaints/new"
                element={
                  <ProtectedRoute allowedRoles={["admin", "m_admin"]}>
                    <NewComplaintPage />
                  </ProtectedRoute>
                }
              />
              <Route path="/complaints/:id" element={<ComplaintDetailsPage />} />
              <Route path="/notifications" element={<NotificationsPage />} />
              <Route path="/reverification" element={<ReverificationPage />} />
              <Route
                path="/daily-reports"
                element={
                  <ProtectedRoute allowedRoles={["admin"]}>
                    <DailyReportsPage />
                  </ProtectedRoute>
                }
              />
              <Route path="/report-intelligence" element={<ReportIntelligencePage />} />
              <Route
                path="/export"
                element={
                  <ProtectedRoute allowedRoles={["admin", "m_admin"]}>
                    <ExportPage />
                  </ProtectedRoute>
                }
              />
              <Route
                path="/users"
                element={
                  <ProtectedRoute allowedRoles={["admin"]}>
                    <UsersPage />
                  </ProtectedRoute>
                }
              />
              <Route path="/work-items" element={<PlatformWorkItemsPage />} />
              <Route path="/search" element={<SearchResultsPage />} />
            </Route>

            <Route path="/" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </AuthProvider>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
