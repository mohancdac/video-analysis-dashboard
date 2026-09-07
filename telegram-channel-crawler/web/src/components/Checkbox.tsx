import type { InputHTMLAttributes, ReactNode } from "react";
import { useId } from "react";

interface Props extends Omit<InputHTMLAttributes<HTMLInputElement>, "id" | "type"> {
  label: string;
  /** What it costs, or what it changes. Shown under the label, never in a tooltip. */
  hint?: ReactNode;
}

/**
 * A checkbox.
 *
 * The native control is kept for keyboard and screen readers and hidden visually; the box and
 * the tick are drawn beside it. The tick is a real SVG element rather than a background image,
 * because a background image would carry its colour as an encoded literal inside a data URI —
 * a hex the token file does not own and no check can see through the encoding.
 */
export function Checkbox({ label, hint, className = "", ...rest }: Props) {
  const id = useId();
  return (
    <label htmlFor={id} className={`flex cursor-pointer items-start gap-2.5 ${className}`}>
      <span className="relative mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center">
        <input
          {...rest}
          id={id}
          type="checkbox"
          className={[
            "peer h-4 w-4 cursor-pointer appearance-none rounded-sm border",
            "border-surface-line-strong bg-surface-page",
            "checked:border-accent checked:bg-accent",
            "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
          ].join(" ")}
        />
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={3.4}
          strokeLinecap="round"
          strokeLinejoin="round"
          aria-hidden
          className="pointer-events-none absolute h-2.5 w-2.5 text-ink-head opacity-0 peer-checked:opacity-100"
        >
          <path d="M5 12.5l4.5 4.5L19 7" />
        </svg>
      </span>
      <span>
        <span className="text-md text-ink-body">{label}</span>
        {hint && <span className="mt-0.5 block text-sm text-ink-faint">{hint}</span>}
      </span>
    </label>
  );
}
