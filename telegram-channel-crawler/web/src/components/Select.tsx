import type { SelectHTMLAttributes } from "react";
import { useId } from "react";

interface Option {
  value: string;
  label: string;
}

interface Props extends Omit<SelectHTMLAttributes<HTMLSelectElement>, "id" | "children"> {
  label: string;
  options: Option[];
}

export function Select({ label, options, className = "", ...rest }: Props) {
  const id = useId();
  return (
    <div className="flex flex-col">
      <label htmlFor={id} className="mb-1.5 text-base text-ink-muted">
        {label}
      </label>
      <select
        {...rest}
        id={id}
        className={[
          "h-control rounded border border-surface-line-strong bg-surface-page px-2.5",
          "text-md text-ink-head focus:outline-none focus-visible:ring-2",
          "focus-visible:ring-accent/60",
          className,
        ].join(" ")}
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </div>
  );
}
