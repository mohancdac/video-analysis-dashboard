import type { ReactNode } from "react";

/**
 * A selectable row in a list that drives a detail panel beside it.
 *
 * A real button rather than a styled div: this is how the list is reached by keyboard, and a
 * div with an onClick is invisible to every reader who does not use a mouse.
 */
export function ListRow({ selected, onSelect, children }: {
  selected: boolean;
  onSelect: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-current={selected ? "true" : undefined}
      className={[
        "flex w-full items-center gap-2 rounded px-2 py-1 text-left",
        "focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60",
        selected ? "bg-accent-fill" : "hover:bg-surface-page",
      ].join(" ")}
    >
      {children}
    </button>
  );
}
