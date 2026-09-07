import type { ReactNode } from "react";

/** A panel. The only surface that sits above the page. */
export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <div className={`rounded border border-surface-line bg-surface-card ${className}`}>
      {children}
    </div>
  );
}

/** A card's own heading strip, when it needs one. */
export function CardHeader({ title, action }: { title: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex items-center justify-between border-b border-surface-line px-4 py-2.5">
      <h2 className="text-md font-semibold text-ink-head">{title}</h2>
      {action}
    </div>
  );
}
