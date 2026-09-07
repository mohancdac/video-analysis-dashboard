import { Fragment } from "react";

/**
 * Text with the classifier's matched terms marked.
 *
 * Built from the words the score was actually derived from, so a reader can see *why* a
 * message counted rather than being told a number. Case-insensitive, and the terms are escaped
 * before they reach a RegExp — a matched term can be any string the extractor produced,
 * `100%` and `c++` included, and an unescaped one either throws or matches the wrong thing.
 */
function escapeForRegExp(term: string): string {
  return term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function Highlight({ text, terms }: { text: string; terms: string[] }) {
  const wanted = terms.map((t) => t.trim()).filter((t) => t.length > 1);
  if (!text) return null;
  if (wanted.length === 0) return <>{text}</>;

  const pattern = new RegExp(`(${wanted.map(escapeForRegExp).join("|")})`, "gi");
  const parts = text.split(pattern);
  return (
    <>
      {parts.map((part, i) =>
        pattern.test(part) && i % 2 === 1 ? (
          <mark key={i} className="rounded-sm bg-risk-med-fill px-0.5 text-risk-med-text">
            {part}
          </mark>
        ) : (
          <Fragment key={i}>{part}</Fragment>
        ),
      )}
    </>
  );
}
