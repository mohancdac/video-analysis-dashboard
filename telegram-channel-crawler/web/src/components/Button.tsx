import type { ButtonHTMLAttributes } from "react";

type Variant = "primary" | "secondary" | "danger" | "link";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent border-accent text-ink-head hover:bg-accent/90",
  secondary: "bg-surface-card border-surface-line-strong text-ink-body hover:bg-surface-line",
  // Outlined rather than filled, so a destructive action never reads as the obvious next step.
  danger: "bg-risk-high-fill border-risk-high-line text-risk-high-text hover:brightness-125",
  link: "bg-transparent border-transparent text-accent-link hover:text-ink-head px-1.5",
};

interface Props extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  full?: boolean;
}

export function Button({ variant = "secondary", full, className = "", ...rest }: Props) {
  return (
    <button
      {...rest}
      className={[
        "h-control rounded px-3.5 text-md font-semibold border transition-colors",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
        // A disabled control states that it is disabled by going quiet, never by fading the
        // whole thing to unreadable.
        "disabled:cursor-not-allowed disabled:bg-surface-card disabled:border-surface-line",
        "disabled:text-surface-line-strong disabled:hover:bg-surface-card",
        VARIANTS[variant],
        full ? "w-full" : "",
        className,
      ].join(" ")}
    />
  );
}
