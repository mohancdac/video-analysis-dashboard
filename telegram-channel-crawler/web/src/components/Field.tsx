import type { InputHTMLAttributes, ReactNode } from "react";
import { useId } from "react";
import { AlertIcon } from "./icons";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {
  label: string;
  /** Shown under the control. A rule the analyst needs before typing, not after failing. */
  hint?: ReactNode;
  /** A problem with what was typed. Marks the control and is announced to screen readers. */
  error?: ReactNode;
}

export function Field({ label, hint, error, className = "", ...rest }: Props) {
  const id = useId();
  const describedBy = [hint ? `${id}-hint` : null, error ? `${id}-error` : null]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="flex flex-col">
      <label htmlFor={id} className="mb-1.5 text-base text-ink-muted">
        {label}
      </label>
      <input
        {...rest}
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy || undefined}
        className={[
          "h-control w-full rounded border px-2.5 text-md text-ink-head",
          "bg-surface-page placeholder:text-surface-line-strong",
          "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
          error ? "border-risk-high-line" : "border-surface-line-strong",
          className,
        ].join(" ")}
      />
      {hint && !error && (
        <p id={`${id}-hint`} className="mt-1.5 text-sm text-ink-faint">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} className="mt-1.5 flex items-start gap-1.5 text-sm text-risk-high-text">
          <AlertIcon className="mt-px shrink-0" size={13} />
          <span>{error}</span>
        </p>
      )}
    </div>
  );
}
