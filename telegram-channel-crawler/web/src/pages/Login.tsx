/**
 * Signing in.
 *
 * Two forms behind one screen. The second appears only when the API refuses a sign-in with
 * `must_change_password`: an analyst holding a temporary password gets NO session until they
 * replace it, which is the whole of what that flag is for. Issuing one anyway would hand out
 * a full-power session that never has to change the password.
 */
import { useState } from "react";
import type { FormEvent } from "react";
import { ApiError, NetworkError, auth } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { Banner, Button, CrawlerMark, Field, SpinnerIcon } from "@/components";

/** From `domain/policy/credentials.py`. Stated before they type, not after they fail. */
const PASSWORD_RULE = "At least 6 characters, using at least 3 different ones. Length is what matters; there are no symbol rules.";

type Refusal = { tone: "error" | "warning"; message: string } | null;

export function Login() {
  const { signIn } = useAuth();

  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [refusal, setRefusal] = useState<Refusal>(null);
  const [busy, setBusy] = useState(false);

  // Set when the API says this password is temporary. Carries the username the API confirmed,
  // so the change form is never guessing whose password it is replacing.
  const [mustChange, setMustChange] = useState<string | null>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);

  function describe(error: unknown): Refusal {
    if (error instanceof NetworkError) return { tone: "warning", message: error.message };
    if (error instanceof ApiError) {
      // 429 is a limit the caller hit and will clear on its own; everything else is a refusal.
      return { tone: error.status === 429 ? "warning" : "error", message: error.message };
    }
    return { tone: "error", message: "Something went wrong signing in." };
  }

  async function onSignIn(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setRefusal(null);
    try {
      await signIn(username, password);
    } catch (error) {
      if (error instanceof ApiError && error.reason === "must_change_password") {
        // Branching on the code, never the sentence: the wording is written for a person and
        // improving it must not break this screen.
        setMustChange(typeof error.body.username === "string" ? error.body.username : username);
        setCurrent(password);
        setPassword("");
        setRefusal({ tone: "warning", message: error.message });
      } else {
        setRefusal(describe(error));
      }
    } finally {
      setBusy(false);
    }
  }

  async function onChangePassword(event: FormEvent) {
    event.preventDefault();
    setFieldError(null);
    if (next !== confirm) {
      // Checked here because the API never sees the confirmation field — it is this screen's
      // question, not the server's.
      setFieldError("The two passwords do not match.");
      return;
    }
    setBusy(true);
    setRefusal(null);
    try {
      await auth.changePassword(mustChange!, current, next);
      // The change revokes every session the old password opened, so there is nothing to
      // resume — sign in again with the new one.
      await signIn(mustChange!, next);
    } catch (error) {
      if (error instanceof ApiError && error.status === 400) setFieldError(error.message);
      else setRefusal(describe(error));
    } finally {
      setBusy(false);
    }
  }

  // A failed sign-in marks BOTH fields. Marking one would say which half was right, which is
  // exactly what the identical wording for a bad username and a bad password exists to avoid.
  const credentialsRejected = refusal?.tone === "error" && !mustChange;

  return (
    <main className="flex min-h-screen flex-col items-center justify-center px-5 py-10">
      <header className="mb-6 flex flex-col items-center gap-1.5">
        <CrawlerMark className="text-accent" />
        <h1 className="text-lg font-semibold tracking-tight text-ink-head">Channel Crawler</h1>
        <p className="text-base text-ink-faint">Investigation console</p>
      </header>

      <div className="w-96 rounded border border-surface-line bg-surface-card p-5.5 px-5.5 py-5">
        {refusal && (
          <div className="mb-4.5 mb-4">
            <Banner tone={refusal.tone}>{refusal.message}</Banner>
          </div>
        )}

        {!mustChange ? (
          <form className="flex flex-col gap-3.5" onSubmit={onSignIn} noValidate>
            <Field
              label="Username"
              name="username"
              autoComplete="username"
              autoFocus
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className={credentialsRejected ? "border-risk-high-line" : ""}
            />
            <Field
              label="Password"
              name="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className={credentialsRejected ? "border-risk-high-line" : ""}
            />
            <Button type="submit" variant="primary" full disabled={busy} className="mt-0.5">
              {busy ? (
                <span className="inline-flex items-center gap-2">
                  <SpinnerIcon /> Signing in
                </span>
              ) : (
                "Sign in"
              )}
            </Button>
          </form>
        ) : (
          <form className="flex flex-col gap-3.5" onSubmit={onChangePassword} noValidate>
            <Field
              label="Temporary password"
              type="password"
              autoComplete="current-password"
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
            />
            <Field
              label="New password"
              type="password"
              autoComplete="new-password"
              autoFocus
              hint={PASSWORD_RULE}
              error={fieldError ?? undefined}
              value={next}
              onChange={(e) => setNext(e.target.value)}
            />
            <Field
              label="Confirm new password"
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(e) => setConfirm(e.target.value)}
            />
            <Button type="submit" variant="primary" full disabled={busy} className="mt-0.5">
              {busy ? (
                <span className="inline-flex items-center gap-2">
                  <SpinnerIcon /> Setting password
                </span>
              ) : (
                "Set password and sign in"
              )}
            </Button>
          </form>
        )}
      </div>

      <footer className="mt-3.5 flex w-96 items-center justify-between">
        <span className="text-sm text-surface-line-strong">
          Accounts are created by an administrator.
        </span>
        <span className="font-mono text-xs text-surface-line">default</span>
      </footer>
    </main>
  );
}
