/**
 * Stroke icons on a 24px grid, drawn rather than imported.
 *
 * No emoji and no icon font: an emoji renders as somebody else's artwork at a size we do not
 * control, and a font is a download this box cannot make.
 */
interface IconProps {
  size?: number;
  className?: string;
}

const base = (size: number) => ({
  width: size,
  height: size,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
});

export function AlertIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg {...base(size)} strokeWidth={1.9} className={className}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7.5v5.5" />
      <path d="M12 16.4v.2" />
    </svg>
  );
}

export function InfoIcon({ size = 16, className = "" }: IconProps) {
  return (
    <svg {...base(size)} strokeWidth={1.9} className={className}>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 11v5.5" />
      <path d="M12 7.6v.2" />
    </svg>
  );
}

/** The product mark: a magnifier over a clock hand — searching, over time. */
export function CrawlerMark({ size = 26, className = "" }: IconProps) {
  return (
    <svg {...base(size)} strokeWidth={1.6} className={className}>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M15.8 15.8 21 21" />
      <path d="M11 7.6v3.4l2.4 1.4" />
    </svg>
  );
}

export function SpinnerIcon({ size = 15, className = "" }: IconProps) {
  return (
    <svg {...base(size)} strokeWidth={2.2} className={`animate-spin ${className}`}>
      <path d="M12 3a9 9 0 1 0 9 9" />
    </svg>
  );
}
