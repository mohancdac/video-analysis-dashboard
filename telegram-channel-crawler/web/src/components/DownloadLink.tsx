/**
 * A file the API produces, fetched by the browser as a plain navigation.
 *
 * An anchor rather than a fetch-and-blob: the session cookie rides along, the browser names
 * the file from the response headers, and a large export never has to be held in memory here.
 */
export function DownloadLink({ href, children, title, unavailable }: {
  href: string;
  children: React.ReactNode;
  title?: string;
  /**
   * Why this file cannot be produced right now, if it cannot.
   *
   * Rendered as inert text carrying the reason rather than as a link that answers 503. A
   * control that fails on click tells the reader nothing they can act on, and the reason —
   * "no Chrome on this machine" — is exactly what somebody needs to fix it.
   */
  unavailable?: string | null;
}) {
  if (unavailable) {
    return (
      <span
        title={unavailable}
        aria-disabled
        className="inline-flex h-control-sm cursor-not-allowed items-center rounded border border-dashed border-surface-line px-3 text-md text-ink-faint"
      >
        {children}
        <span className="ml-1.5 text-xs">({unavailable})</span>
      </span>
    );
  }
  return (
    <a
      href={href}
      title={title}
      className="inline-flex h-control-sm items-center rounded border border-surface-line-strong bg-surface-card px-3 text-md text-ink-body transition-colors hover:bg-surface-line focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/60"
    >
      {children}
    </a>
  );
}
