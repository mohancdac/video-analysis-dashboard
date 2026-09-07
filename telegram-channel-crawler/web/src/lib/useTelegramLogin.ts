/**
 * The interactive Telegram login, as one state machine.
 *
 * The pending Telethon client lives in the API process, keyed by session name, so a login
 * begun through one request must be finished through the next. One hook instance per screen
 * drives the whole tab for that reason: two panels running their own flow against the same
 * session would each hold half of it.
 */
import { useCallback, useState } from "react";
import { control, type LoginStep } from "./api";

export type LoginStage = "idle" | "code" | "password";

/** What to tell the operator right now. Never the code and never the password. */
export interface LoginNote {
  tone: "notice" | "warning" | "error";
  text: string;
}

export interface TelegramLogin {
  /** The session being signed in, or "" when nothing is in flight. */
  session: string;
  stage: LoginStage;
  busy: boolean;
  note: LoginNote | null;
  begin: (session: string, phone: string, credentials?: { apiId: number | null; apiHash: string }) => Promise<void>;
  submitCode: (code: string) => Promise<void>;
  submitPassword: (password: string) => Promise<void>;
  cancel: () => Promise<void>;
}

export function useTelegramLogin(
  /** Called once the session is signed in. `already` lands here too — see below. */
  onSignedIn: (session: string, message: string) => void,
): TelegramLogin {
  const [session, setSession] = useState("");
  const [stage, setStage] = useState<LoginStage>("idle");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<LoginNote | null>(null);

  const step = useCallback(
    async (target: string, call: () => Promise<LoginStep>) => {
      setBusy(true);
      setNote(null);
      try {
        const result = await call();
        if (result.status === "error") {
          setNote({ tone: "error", text: result.message });
          return;
        }
        if (result.status === "code_sent") {
          setSession(target);
          setStage("code");
          setNote({ tone: "notice", text: result.message });
          return;
        }
        if (result.status === "need_2fa") {
          setStage("password");
          setNote({ tone: "notice", text: result.message });
          return;
        }
        // `ok` and `already`. They are different findings — nothing was sent to the phone in
        // the second case and no code is coming — but both leave the session signed in, which
        // is what the caller acts on.
        setSession("");
        setStage("idle");
        setNote(null);
        onSignedIn(target, result.message);
      } catch (error) {
        setNote({
          tone: "error",
          text: error instanceof Error ? error.message : "The login step did not go through.",
        });
      } finally {
        setBusy(false);
      }
    },
    [onSignedIn],
  );

  const begin = useCallback(
    (target: string, phone: string, credentials?: { apiId: number | null; apiHash: string }) =>
      step(target, () =>
        control.loginBegin(target, {
          phone,
          // Omitted for a re-login: the server reads this account's own credentials from the
          // roster, and an api_hash must never travel to a browser to be sent back.
          api_id: credentials?.apiId ?? null,
          api_hash: credentials?.apiHash ?? "",
        }),
      ),
    [step],
  );

  const submitCode = useCallback(
    (code: string) => step(session, () => control.loginCode(session, code)),
    [session, step],
  );

  const submitPassword = useCallback(
    (password: string) => step(session, () => control.loginPassword(session, password)),
    [session, step],
  );

  const cancel = useCallback(async () => {
    const target = session;
    setSession("");
    setStage("idle");
    setNote(null);
    if (!target) return;
    // The pending client is disconnected server-side. A failure here leaves a connected
    // client behind, which is worth nothing to say to the operator who is walking away.
    await control.loginCancel(target).catch(() => undefined);
  }, [session]);

  return { session, stage, busy, note, begin, submitCode, submitPassword, cancel };
}
