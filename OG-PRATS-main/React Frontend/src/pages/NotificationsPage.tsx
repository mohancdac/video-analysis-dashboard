import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Bell, CheckCheck } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { PageHeader } from "../components/ui/MetricCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import type { Notification, NotificationListResponse } from "../types/notification";

function useNotifications() {
  return useQuery({
    queryKey: ["notifications"],
    queryFn: () => apiGet<NotificationListResponse>("/notifications", { limit: 30, unread_only: true }),
  });
}

export default function NotificationsPage() {
  const { data, isPending, error, refetch } = useNotifications();
  const queryClient = useQueryClient();
  const navigate = useNavigate();

  const markReadMutation = useMutation({
    mutationFn: (notificationId: string) => apiPost<{ marked_read: boolean }>(`/notifications/${notificationId}/read`),
    onSuccess: (_result, notificationId) => {
      // Remove just this one notification from the cached list -- unread_only
      // means a read notification would no longer belong there anyway.
      // No refetch, no touching the Dashboard or any other page's cache.
      queryClient.setQueryData<NotificationListResponse>(["notifications"], (prev) => {
        if (!prev) return prev;
        return {
          notifications: prev.notifications.filter((n) => n.id !== notificationId),
          unread_count: Math.max(0, prev.unread_count - 1),
        };
      });
    },
  });

  const markAllReadMutation = useMutation({
    mutationFn: () => apiPost<{ marked_read_count: number }>("/notifications/mark-all-read"),
    onSuccess: () => {
      queryClient.setQueryData<NotificationListResponse>(["notifications"], { notifications: [], unread_count: 0 });
    },
  });

  function handleClick(notification: Notification) {
    if (!notification.is_read) markReadMutation.mutate(notification.id);

    // Actionable destination, matching what each notification type means --
    // Report Submitted lives on Daily Reports (which also holds the
    // M-Admin Google Docs restriction), everything else with a
    // complaint_id goes to that Complaint's Details page.
    if (notification.notification_type === "REPORT_SUBMITTED") {
      navigate("/daily-reports");
    } else if (notification.complaint_id) {
      navigate(`/complaints/${notification.complaint_id}`);
    }
  }

  if (isPending) return <LoadingState label="Loading notifications…" />;
  if (error) return <ErrorState title="Unable to load notifications" onRetry={() => refetch()} />;

  const notifications = data?.notifications ?? [];

  return (
    <div className="page">
      <PageHeader
        icon={<Bell size={22} />}
        title="Notifications"
        actions={notifications.length > 0 && (
          <button className="btn-secondary" onClick={() => markAllReadMutation.mutate()} disabled={markAllReadMutation.isPending}>
            <CheckCheck size={14} /> Mark all as read
          </button>
        )}
      />
      {data && data.unread_count > 0 && <span className="badge-count" style={{ marginTop: -14, display: "inline-block", marginBottom: 14 }}>{data.unread_count} unread</span>}

      {notifications.length === 0 ? (
        <EmptyState icon={<Bell size={19} />} title="No unread notifications" body="You're all caught up." />
      ) : (
        <div className="notification-list">
          {notifications.map((n) => (
            <div key={n.id} className="notification-card" onClick={() => handleClick(n)}>
              <Bell size={15} className="notification-icon" />
              <div>
                <div className="notification-title">{n.title}</div>
                <div className="notification-message">{n.message}</div>
                <div className="notification-time">{n.created_at ? new Date(n.created_at).toLocaleString() : ""}</div>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
