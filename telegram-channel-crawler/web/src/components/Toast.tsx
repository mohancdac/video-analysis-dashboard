import { useEffect } from "react";
import type { ReactNode } from "react";
import { AlertIcon, InfoIcon } from "./icons";

/**
 * What just happened, briefly.
 *
 * **Never a bare "Done".** A toast carries the id or the reason, because it is the only trace
 * left after it fades — and half of what these confirm (a queued task, a registered seed) is
 * something an analyst will need to refer to a minute later.
 */
export interface ToastMessage {
  id: number;
  tone: "ok" | "error";
  text: ReactNode;
}

export function Toast({ message, onDismiss }: {
  message: ToastMessage;
  onDismiss: (id: number) => void;
}) {
  useEffect(() => {
    // Errors stay until dismissed: a refusal that vanishes before it is read is a refusal
    // nobody acts on.
    if (message.tone === "error") return;
    const timer = setTimeout(() => onDismiss(message.id), 6000);
    return () => clearTimeout(timer);
  }, [message, onDismiss]);

  const ok = message.tone === "ok";
  const Icon = ok ? InfoIcon : AlertIcon;
  return (
    <div
      role="status"
      className={[
        "flex items-start gap-2.5 rounded border px-3 py-2.5 text-base bg-surface-card",
        ok ? "border-live-line text-ink-body" : "border-risk-high-line text-ink-body",
      ].join(" ")}
    >
      <Icon size={14} className={`mt-px shrink-0 ${ok ? "text-live-text" : "text-risk-high-text"}`} />
      <div className="leading-relaxed">{message.text}</div>
      <button
        onClick={() => onDismiss(message.id)}
        aria-label="Dismiss"
        className="ml-auto shrink-0 text-ink-faint hover:text-ink-body"
      >
        <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"
             strokeWidth={2} strokeLinecap="round" aria-hidden>
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      </button>
    </div>
  );
}

export function ToastStack({ messages, onDismiss }: {
  messages: ToastMessage[];
  onDismiss: (id: number) => void;
}) {
  if (messages.length === 0) return null;
  return (
    <div className="fixed bottom-5 right-5 z-50 flex w-96 flex-col gap-2">
      {messages.map((m) => (
        <Toast key={m.id} message={m} onDismiss={onDismiss} />
      ))}
    </div>
  );
}
