import type { ReactNode } from "react";
import { Inbox, Loader2, ServerCrash } from "lucide-react";

export function EmptyState({
  icon,
  title,
  body,
  action,
}: {
  icon?: ReactNode;
  title: string;
  body?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="state-block">
      <div className="state-block-icon">{icon ?? <Inbox size={19} />}</div>
      <div className="state-block-title">{title}</div>
      {body && <div className="state-block-body">{body}</div>}
      {action && <div className="state-block-actions">{action}</div>}
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  body,
  onRetry,
}: {
  title?: string;
  body?: ReactNode;
  onRetry?: () => void;
}) {
  return (
    <div className="state-block">
      <div className="state-block-icon is-danger"><ServerCrash size={19} /></div>
      <div className="state-block-title">{title}</div>
      {body && <div className="state-block-body">{body}</div>}
      {onRetry && (
        <div className="state-block-actions">
          <button className="btn-secondary" onClick={onRetry}>Retry</button>
        </div>
      )}
    </div>
  );
}

export function LoadingState({ label = "Loading…" }: { label?: string }) {
  return (
    <div className="loading-row">
      <Loader2 size={15} className="spin-icon" style={{ animation: "spin 0.7s linear infinite" }} />
      {label}
    </div>
  );
}
