import type { ReactNode } from "react";

/**
 * The top of a screen: what it is, and one line on what it answers.
 *
 * The subtitle is not decoration. Every screen here reports on evidence, and a reader needs to
 * know what a page is a view *of* before they can read a number on it.
 */
export function PageHeader({ title, subtitle, action }: {
  title: string;
  subtitle?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="mb-6 flex items-start justify-between gap-6">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink-head">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-base text-ink-faint">{subtitle}</p>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
