/**
 * Move through a paged listing, and say what part of it is on screen.
 *
 * **The range and the total are the point, not the buttons.** A table showing 200 of 7,675
 * with nothing to say so reads as a table of 200, which is how a whole band comes to look
 * like a short list. So this always states "201 to 400 of 7,675" even on the first page, and
 * it renders nothing at all only when everything already fits.
 *
 * Page numbers rather than Next alone, because the question an analyst has is usually "how
 * much more of this is there" rather than "what comes after this screen". The window around
 * the current page is capped: 39 numbered buttons is not navigation.
 */
import { Button } from "./Button";

interface Props {
  /** Index of the first row on screen, zero-based. */
  offset: number;
  /** How many rows one page holds. */
  limit: number;
  /** How many rows the filter matched, not how many were sent. */
  total: number;
  onChange: (offset: number) => void;
  /** Held while a page is in flight, so a double press cannot queue two reads. */
  busy?: boolean;
}

/** How many numbered buttons to draw around the current page. */
const WINDOW = 5;

export function Pager({ offset, limit, total, onChange, busy = false }: Props) {
  const pages = Math.max(1, Math.ceil(total / limit));
  const current = Math.floor(offset / limit);
  const first = total === 0 ? 0 : offset + 1;
  const last = Math.min(offset + limit, total);

  // One page is not a pager. Saying "1 to 12 of 12" beside two dead buttons is furniture.
  if (total <= limit) return null;

  const start = Math.max(0, Math.min(current - Math.floor(WINDOW / 2), pages - WINDOW));
  const numbers = Array.from({ length: Math.min(WINDOW, pages) }, (_, i) => start + i);

  return (
    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-surface-line pt-3">
      <p className="text-sm text-ink-faint">
        Showing{" "}
        <span className="font-semibold text-ink-body">
          {first.toLocaleString()} to {last.toLocaleString()}
        </span>{" "}
        of {total.toLocaleString()}
      </p>

      <div className="ml-auto flex flex-wrap items-center gap-1.5">
        <Button
          disabled={busy || current === 0}
          onClick={() => onChange(Math.max(0, offset - limit))}
          className="h-control-sm px-2.5"
        >
          Previous
        </Button>

        {/* Page 1 is always reachable. Without it, walking back from page 40 is forty presses
            or a reload, and a reload loses the tab and the filter with it. */}
        {start > 0 && (
          <>
            <Button disabled={busy} onClick={() => onChange(0)} className="h-control-sm px-2.5">
              1
            </Button>
            {start > 1 && <span className="px-0.5 text-sm text-ink-faint">…</span>}
          </>
        )}

        {numbers.map((index) => (
          <Button
            key={index}
            variant={index === current ? "primary" : "secondary"}
            disabled={busy}
            onClick={() => onChange(index * limit)}
            className="h-control-sm px-2.5 tabular-nums"
          >
            {index + 1}
          </Button>
        ))}

        {start + numbers.length < pages && (
          <>
            {start + numbers.length < pages - 1 && (
              <span className="px-0.5 text-sm text-ink-faint">…</span>
            )}
            <Button
              disabled={busy}
              onClick={() => onChange((pages - 1) * limit)}
              className="h-control-sm px-2.5"
            >
              {pages.toLocaleString()}
            </Button>
          </>
        )}

        <Button
          disabled={busy || last >= total}
          onClick={() => onChange(offset + limit)}
          className="h-control-sm px-2.5"
        >
          Next
        </Button>
      </div>
    </div>
  );
}
