export interface Notification {
  id: string;
  notification_type: string;
  title: string;
  message: string;
  complaint_id: string | null;
  created_at: string | null;
  is_read: boolean;
}

export interface NotificationListResponse {
  notifications: Notification[];
  unread_count: number;
}
