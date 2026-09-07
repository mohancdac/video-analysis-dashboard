import type { ReactNode } from "react";

/**
 * Anything an analyst may copy: channel ids, handles, hashes, wallet addresses.
 *
 * Monospaced because these get transcribed into reports and tickets, and a proportional font
 * makes `l` and `1`, `0` and `O` indistinguishable in exactly the strings where that matters.
 */
export function Mono({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <span className={`font-mono text-xs ${className}`}>{children}</span>;
}
