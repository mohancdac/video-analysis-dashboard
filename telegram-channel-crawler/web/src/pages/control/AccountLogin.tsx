/**
 * The code and two-factor steps of a Telegram login, wherever one is in progress.
 *
 * One component for both the new-account form and a logged-out account's card, because the
 * flow is one flow: the server holds a single pending client per session.
 */
import { useEffect, useState } from "react";
import type { TelegramLogin } from "@/lib/useTelegramLogin";
import { Banner, Button, Field, Mono } from "@/components";

export function AccountLogin({ login }: { login: TelegramLogin }) {
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");

  // Nothing typed survives a stage change. The code is spent once and the password is a
  // credential — neither should sit in a field after the step that used it.
  useEffect(() => {
    setCode("");
    setPassword("");
  }, [login.stage, login.session]);

  if (login.stage === "idle") return null;

  return (
    <div className="mt-3 space-y-3 rounded border border-accent-line bg-accent-fill p-3">
      <p className="text-base text-ink-body">
        Signing in <Mono>{login.session}</Mono>. The code arrives{" "}
        <span className="font-semibold">in the Telegram app itself</span>. The "Telegram"
        service chat, not an SMS.
      </p>

      {login.note && <Banner tone={login.note.tone}>{login.note.text}</Banner>}

      {login.stage === "code" ? (
        <Field
          label="Login code"
          value={code}
          autoComplete="one-time-code"
          inputMode="numeric"
          onChange={(e) => setCode(e.target.value)}
          hint="Five digits, from the Telegram service chat."
        />
      ) : (
        <Field
          label="Two-factor password"
          type="password"
          value={password}
          autoComplete="current-password"
          onChange={(e) => setPassword(e.target.value)}
          hint="This account has two-step verification on. The password is never logged or audited."
        />
      )}

      <div className="flex gap-2">
        {login.stage === "code" ? (
          <Button
            variant="primary"
            disabled={login.busy || !code.trim()}
            onClick={() => void login.submitCode(code.trim())}
          >
            {login.busy ? "Signing in…" : "Sign in"}
          </Button>
        ) : (
          <Button
            variant="primary"
            disabled={login.busy || !password}
            onClick={() => void login.submitPassword(password)}
          >
            {login.busy ? "Signing in…" : "Complete login"}
          </Button>
        )}
        <Button disabled={login.busy} onClick={() => void login.cancel()}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
