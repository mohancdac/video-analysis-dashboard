import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { AuthUser } from "../auth/types";

interface ProtectedRouteProps {
  children: ReactNode;
  allowedRoles?: AuthUser["role"][]; // omit to allow any authenticated role
}

export default function ProtectedRoute({ children, allowedRoles }: ProtectedRouteProps) {
  const { isAuthenticated, isLoading, user } = useAuth();
  const location = useLocation();

  if (isLoading) {
    // Session restoration in progress -- equivalent to the Streamlit
    // app's "pending" state, but resolved by a real useEffect instead of
    // a rerun loop. Never render "not authenticated" while this is true.
    return <div className="full-page-loading">Restoring your session…</div>;
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (allowedRoles && user && !allowedRoles.includes(user.role)) {
    const landingPage = user.role === "analyst" ? "/my-work" : "/dashboard";
    return <Navigate to={landingPage} replace />;
  }

  return <>{children}</>;
}
