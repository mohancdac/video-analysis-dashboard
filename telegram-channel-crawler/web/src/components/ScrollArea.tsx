import { forwardRef } from "react";
import type { ReactNode, UIEventHandler } from "react";

/**
 * A panel body that scrolls inside itself.
 *
 * For lists that are not tables — stacked cards, long note lists. `Table` has its own
 * bounded-height mode with a pinned header; this is the same rule for everything else, so a
 * screen never solves it twice with two different numbers.
 */

/** One panel's worth of rows before it starts scrolling. About a dozen table rows. */
export const PANEL_HEIGHT = 440;

/** Shorter, for a panel that sits beside another and must not out-stretch it. */
export const HALF_PANEL_HEIGHT = 320;

/**
 * `ref` and `onScroll` are forwarded because a panel that follows a live log has to read its
 * own scroll position: snapping to the bottom on every refresh makes the line somebody just
 * stopped on impossible to read. Nothing else about the component changes.
 */
export const ScrollArea = forwardRef<HTMLDivElement, {
  children: ReactNode;
  height?: number;
  className?: string;
  onScroll?: UIEventHandler<HTMLDivElement>;
}>(function ScrollArea({ children, height = PANEL_HEIGHT, className = "", onScroll }, ref) {
  return (
    <div
      ref={ref}
      onScroll={onScroll}
      style={{ maxHeight: height }}
      className={`overflow-y-auto ${className}`}
    >
      {children}
    </div>
  );
});
