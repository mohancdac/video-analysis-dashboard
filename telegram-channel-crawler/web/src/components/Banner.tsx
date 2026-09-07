import type { ReactNode } from "react";
import { AlertIcon, InfoIcon } from "./icons";

/**
 * A statement about what just happened.
 *
 * Three tones and no more. `error` is a refusal, `warning` is a limit the caller hit, `notice`
 * is something they must act on that is nobody's fault. Nothing here is a success toast —
 * a banner that congratulates the reader is a banner they learn to skip.
 */
type Tone = "error" | "warning" | "notice";

const TONES: Record<Tone, string> = {
  error: "bg-risk-high-fill border-risk-high-line text-risk-high-text",
  warning: "bg-risk-med-fill border-risk-med-line text-risk-med-text",
  notice: "bg-accent-fill border-accent-line text-accent-link",
};

export function Banner({ tone, children }: { tone: Tone; children: ReactNode }) {
  const Icon = tone === "notice" ? InfoIcon : AlertIcon;
  return (
    <div
      // `alert` so a screen reader announces it when it appears; a sign-in refusal that only
      // exists visually is one a keyboard user never hears.
      role="alert"
      className={`flex items-start gap-2.5 rounded border px-3 py-2.5 text-base ${TONES[tone]}`}
    >
      <Icon className="mt-px shrink-0" size={15} />
      <div className="leading-relaxed">{children}</div>
    </div>
  );
}
