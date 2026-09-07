import { useId } from "react";

/** A bounded number, where the range itself is information — a risk threshold, a render cap. */
export function Slider({ label, value, onChange, min, max, step = 1, hint, format }: {
  label: string;
  value: number;
  onChange: (value: number) => void;
  min: number;
  max: number;
  step?: number;
  hint?: string;
  format?: (value: number) => string;
}) {
  const id = useId();
  return (
    <div>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-base text-ink-muted">{label}</label>
        <span className="font-mono text-xs text-ink-body">
          {format ? format(value) : value.toLocaleString()}
        </span>
      </div>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-surface-line accent-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
      />
      {hint && <p className="mt-1.5 text-sm text-ink-faint">{hint}</p>}
    </div>
  );
}
