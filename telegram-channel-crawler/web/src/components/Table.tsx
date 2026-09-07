import type { ReactNode } from "react";

export interface Column<T> {
  key: string;
  header: ReactNode;
  render: (row: T) => ReactNode;
  align?: "left" | "right";
  width?: string;
}

interface Props<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  /** Shown instead of an empty body. Use `<EmptyState>` — it says which kind of empty. */
  empty: ReactNode;
  /**
   * Tallest the body may get before it scrolls inside itself, in px.
   *
   * A page of stacked panels each running to its own natural length is a page nobody can
   * navigate: reaching the third panel means scrolling past four hundred rows of the first,
   * and the panel headings stop being reachable at all. Bounded here rather than per screen,
   * so every table on the console behaves the same way.
   */
  maxHeight?: number;
}

/**
 * A table.
 *
 * **Rows never stripe.** A coloured row would compete with the risk band, which is the only
 * colour in a table here that carries a claim. The separator is a hairline and nothing else.
 *
 * **A long table scrolls inside itself** when given a `maxHeight`, with the header pinned.
 * The alternative is a page whose later panels are unreachable behind the first one's rows.
 */
export function Table<T>({ columns, rows, rowKey, empty, maxHeight }: Props<T>) {
  if (rows.length === 0) {
    return <div className="rounded border border-surface-line bg-surface-card p-6">{empty}</div>;
  }
  return (
    <div
      className="overflow-auto rounded border border-surface-line"
      style={maxHeight ? { maxHeight } : undefined}
    >
      <table className="w-full border-collapse bg-surface-card">
        <thead>
          <tr>
            {columns.map((c) => (
              <th
                key={c.key}
                style={c.width ? { width: c.width } : undefined}
                className={[
                  // Sticky, and opaque. A transparent header would let the rows scroll
                  // through the column names, which is worse than no header at all.
                  //
                  // The rule under it is a shadow, not a border: with `border-collapse:
                  // collapse` a border on a sticky cell is painted with the table rather than
                  // with the cell, so it scrolls away and leaves the header floating.
                  "sticky top-0 z-10 bg-surface-card shadow-[inset_0_-1px_0_theme(colors.surface.line)]",
                  "px-3 py-2 text-xs font-semibold uppercase",
                  "tracking-wide text-ink-faint",
                  c.align === "right" ? "text-right" : "text-left",
                ].join(" ")}
              >
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={rowKey(row)}>
              {columns.map((c) => (
                <td
                  key={c.key}
                  className={[
                    "border-b border-surface-page px-3 py-2.5 align-top text-md text-ink-body",
                    c.align === "right" ? "text-right" : "text-left",
                  ].join(" ")}
                >
                  {c.render(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
