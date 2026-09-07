/**
 * The two markers the handler docstrings actually use, and nothing else.
 *
 * Measured across the 79 described endpoints: 44 carry `code` and 27 carry **bold**. Rendered
 * as plain text those read as literal asterisks and backticks in the middle of a sentence. A
 * markdown library would be a large dependency for two markers, and would then also interpret
 * everything else a docstring happens to contain: a glob written with two asterisks turns into
 * bold text and stops being a path.
 */
import { Mono } from "@/components";

/** `code` and **bold**, split in one pass so neither can consume the other's markers. */
export function Markdown({ text }: { text: string }) {
  const parts = text.split(/(`[^`]+`|\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((part, index) => {
        if (part.startsWith("`") && part.endsWith("`") && part.length > 2) {
          return <Mono key={index} className="text-ink-body">{part.slice(1, -1)}</Mono>;
        }
        if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
          return (
            <strong key={index} className="font-semibold text-ink-body">
              {part.slice(2, -2)}
            </strong>
          );
        }
        return <span key={index}>{part}</span>;
      })}
    </>
  );
}
