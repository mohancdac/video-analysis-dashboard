import { useState } from "react";
import { Button } from "./Button";

/**
 * Copy a value to the clipboard.
 *
 * These get transcribed into reports and tickets, and a wallet address retyped by hand is a
 * wallet address that no longer matches anything.
 */
export function CopyButton({ text, label = "Copy", title }: {
  text: string;
  label?: string;
  title?: string;
}) {
  const [done, setDone] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setDone(true);
      window.setTimeout(() => setDone(false), 1500);
    } catch {
      // A browser can refuse the clipboard outright — an insecure origin, or a denied
      // permission. Saying nothing would look like a copy that worked.
      setDone(false);
    }
  }

  return (
    <Button variant="link" onClick={copy} title={title} className="h-control-sm">
      {done ? "Copied" : label}
    </Button>
  );
}
