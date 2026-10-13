"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useActionState, useState } from "react";

import { signInDemo } from "@/app/actions/auth";
import { Button, Input, Label, Spinner, cx } from "@/components/ui";
import { authClient } from "@/lib/auth-client";

const OAUTH_ERRORS: Record<string, string> = {
  account_not_linked:
    "An account with this email already exists. Sign in with your password, then connect Google from Account.",
  oauth_provider_not_found: "Google sign-in is not configured on this deployment.",
};

function useNext() {
  const next = useSearchParams().get("next") ?? "/overview";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/overview";
}

function GoogleIcon() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-4">
      <path fill="#EA4335" d="M12 10.2v3.9h5.5c-.2 1.3-1.6 3.9-5.5 3.9-3.3 0-6-2.7-6-6.1s2.7-6.1 6-6.1c1.9 0 3.2.8 3.9 1.5l2.7-2.6C16.9 3.1 14.7 2 12 2 6.5 2 2 6.5 2 12s4.5 10 10 10c5.8 0 9.6-4.1 9.6-9.8 0-.7-.1-1.2-.2-1.7H12z" />
    </svg>
  );
}

export function SignInPanel({ google, demo }: { google: boolean; demo: boolean }) {
  const router = useRouter();
  const next = useNext();
  const oauthError = useSearchParams().get("error");
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [error, setError] = useState<string | null>(oauthError ? (OAUTH_ERRORS[oauthError] ?? "Sign-in failed. Try again.") : null);
  const [pending, setPending] = useState(false);
  const [demoState, demoAction, demoPending] = useActionState(signInDemo, undefined);

  async function onEmailSubmit(form: FormData) {
    setError(null);
    setPending(true);
    const email = String(form.get("email") ?? "");
    const password = String(form.get("password") ?? "");
    const { error: err } =
      mode === "signup"
        ? await authClient.signUp.email({ email, password, name: String(form.get("name") ?? "") })
        : await authClient.signIn.email({ email, password });
    setPending(false);
    if (err) {
      setError(err.message ?? "Something went wrong");
      return;
    }
    router.push(next);
    router.refresh();
  }

  return (
    <div className="space-y-6">
      {google && (
        <Button
          variant="secondary"
          className="w-full"
          onClick={() => authClient.signIn.social({ provider: "google", callbackURL: next, errorCallbackURL: "/signin" })}
        >
          <GoogleIcon /> Continue with Google
        </Button>
      )}

      <div>
        <div role="tablist" className="mb-4 flex gap-1">
          {(["signin", "signup"] as const).map((m) => (
            <button
              key={m}
              role="tab"
              aria-selected={mode === m}
              onClick={() => {
                setMode(m);
                setError(null);
              }}
              className={cx("rounded-full px-3 py-1 text-sm", mode === m ? "bg-surface-3 text-fg" : "text-muted hover:text-fg")}
            >
              {m === "signin" ? "Sign in" : "Create account"}
            </button>
          ))}
        </div>
        <form action={onEmailSubmit} className="space-y-3">
          {mode === "signup" && (
            <div className="space-y-1.5">
              <Label htmlFor="name">Name</Label>
              <Input id="name" name="name" autoComplete="name" required maxLength={60} />
            </div>
          )}
          <div className="space-y-1.5">
            <Label htmlFor="email">Email</Label>
            <Input id="email" name="email" type="email" autoComplete="email" required />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              name="password"
              type="password"
              autoComplete={mode === "signup" ? "new-password" : "current-password"}
              minLength={10}
              required
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-danger">
              {error}
            </p>
          )}
          <Button type="submit" variant="primary" className="w-full" disabled={pending}>
            {pending && <Spinner />}
            {mode === "signup" ? "Create account" : "Sign in with email"}
          </Button>
        </form>
      </div>

      {demo && (
        <form action={demoAction} className="border-t border-line pt-5">
          <input type="hidden" name="next" value={next} />
          <Button type="submit" variant="ghost" className="w-full" disabled={demoPending}>
            {demoPending && <Spinner />} Open the demo workspace (no account needed)
          </Button>
          {demoState?.error && <p className="mt-2 text-sm text-danger">{demoState.error}</p>}
        </form>
      )}
    </div>
  );
}
