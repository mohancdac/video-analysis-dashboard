import type { ReactNode } from "react";

export function MetricCard({
  label,
  value,
  icon,
  onClick,
  accent,
}: {
  label: string;
  value: number | string;
  icon?: ReactNode;
  onClick?: () => void;
  accent?: "success" | "danger" | "warning";
}) {
  return (
    <button
      className={`metric-card${accent ? ` is-accent-${accent}` : ""}`}
      onClick={onClick}
      disabled={!onClick}
    >
      <div className="metric-card-head">
        <div className="metric-label">{label}</div>
        {icon}
      </div>
      <div className="metric-value">{value}</div>
    </button>
  );
}

export function PageHeader({
  icon,
  title,
  subtitle,
  actions,
}: {
  icon?: ReactNode;
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="page-header-block">
      <div>
        <h1>
          {icon}
          {title}
        </h1>
        {subtitle && <p className="page-subtitle">{subtitle}</p>}
      </div>
      {actions && <div className="page-actions">{actions}</div>}
    </div>
  );
}
