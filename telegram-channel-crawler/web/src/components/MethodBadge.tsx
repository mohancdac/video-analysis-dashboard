/**
 * An HTTP method, read down a column of endpoints.
 *
 * Drawn from the existing tokens rather than four new colours: a write is the row a reader
 * has to be careful about, which is what the caution palette already means everywhere else.
 */
const TONES: Record<string, string> = {
  GET: "bg-accent-fill border-accent-line text-accent-link",
  POST: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  PUT: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  PATCH: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  DELETE: "bg-risk-high-fill border-risk-high-line text-risk-high-text",
};

export function MethodBadge({ method }: { method: string }) {
  const tone = TONES[method] ?? "bg-surface-page border-surface-line text-ink-faint";
  return (
    <span
      className={`inline-block w-14 shrink-0 rounded border px-1 py-0.5 text-center font-mono text-xs font-semibold ${tone}`}
    >
      {method}
    </span>
  );
}
