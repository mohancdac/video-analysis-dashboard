import { useCallback, useState } from "react";
import type { ReactNode } from "react";
import type { ToastMessage } from "@/components";

let nextId = 1;

/** A small queue of things that just happened. */
export function useToasts() {
  const [messages, setMessages] = useState<ToastMessage[]>([]);

  const push = useCallback((tone: "ok" | "error", text: ReactNode) => {
    setMessages((current) => [...current, { id: nextId++, tone, text }]);
  }, []);

  const dismiss = useCallback((id: number) => {
    setMessages((current) => current.filter((m) => m.id !== id));
  }, []);

  return { messages, push, dismiss };
}
