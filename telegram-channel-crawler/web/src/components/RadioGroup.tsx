import { useId } from "react";

/**
 * A small set of choices, all visible.
 *
 * A select hides every option but one, which is wrong where the options are the decision —
 * "newest first" against "oldest first" is a choice somebody makes by seeing both.
 */
interface Props {
  label: string;
  options: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}

export function RadioGroup({ label, options, value, onChange, disabled }: Props) {
  const name = useId();
  return (
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="mb-1.5 text-base text-ink-muted">{label}</legend>
      <div className="flex flex-wrap gap-1.5">
        {options.map((option) => {
          const id = `${name}-${option.value}`;
          const on = option.value === value;
          return (
            <div key={option.value}>
              <input
                type="radio"
                id={id}
                name={name}
                value={option.value}
                checked={on}
                onChange={() => onChange(option.value)}
                className="peer sr-only"
              />
              <label
                htmlFor={id}
                className={[
                  "block cursor-pointer rounded border px-2.5 py-1.5 text-md",
                  "peer-focus-visible:ring-2 peer-focus-visible:ring-accent/60",
                  on
                    ? "border-accent-line bg-accent-fill text-accent-link"
                    : "border-surface-line-strong bg-surface-page text-ink-body",
                  disabled ? "cursor-not-allowed text-surface-line-strong" : "",
                ].join(" ")}
              >
                {option.label}
              </label>
            </div>
          );
        })}
      </div>
    </fieldset>
  );
}
