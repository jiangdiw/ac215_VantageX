"use client";

import { Check, KeyRound } from "lucide-react";
import { useRouter } from "next/navigation";
import { useActionState, useState } from "react";

import { setPassword } from "@/app/actions/account";
import { Button, Input, Label, Spinner } from "@/components/ui";
import { authClient } from "@/lib/auth-client";

function PasswordFields({ withCurrent }: { withCurrent: boolean }) {
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      {withCurrent && (
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="current">Current password</Label>
          <Input id="current" name="current" type="password" autoComplete="current-password" required />
        </div>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="password">New password</Label>
        <Input id="password" name="password" type="password" autoComplete="new-password" minLength={10} required />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="confirm">Confirm</Label>
        <Input id="confirm" name="confirm" type="password" autoComplete="new-password" minLength={10} required />
      </div>
    </div>
  );
}

function SetPasswordForm() {
  const [state, action, pending] = useActionState(setPassword, undefined);
  return (
    <form action={action} className="space-y-3">
      <PasswordFields withCurrent={false} />
      <div className="flex items-center gap-3">
        <Button type="submit" variant="secondary" disabled={pending}>
          {pending && <Spinner />} Set password
        </Button>
        {state?.ok && <span className="text-sm text-success">Password set. You can now sign in with email too.</span>}
        {state?.error && <span role="alert" className="text-sm text-danger">{state.error}</span>}
      </div>
    </form>
  );
}

function ChangePasswordForm() {
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const [pending, setPending] = useState(false);
  async function onSubmit(form: FormData) {
    const newPassword = String(form.get("password"));
    if (newPassword !== String(form.get("confirm"))) {
      setMessage({ ok: false, text: "Passwords do not match" });
      return;
    }
    setPending(true);
    const { error } = await authClient.changePassword({
      currentPassword: String(form.get("current")),
      newPassword,
      revokeOtherSessions: true,
    });
    setPending(false);
    setMessage(error ? { ok: false, text: error.message ?? "Could not change the password" } : { ok: true, text: "Password changed" });
  }
  return (
    <form action={onSubmit} className="space-y-3">
      <PasswordFields withCurrent />
      <div className="flex items-center gap-3">
        <Button type="submit" variant="secondary" disabled={pending}>
          {pending && <Spinner />} Change password
        </Button>
        {message && (
          <span role={message.ok ? undefined : "alert"} className={message.ok ? "text-sm text-success" : "text-sm text-danger"}>
            {message.text}
          </span>
        )}
      </div>
    </form>
  );
}

export function SignInMethods({
  hasPassword,
  hasGoogle,
  googleAvailable,
}: {
  hasPassword: boolean;
  hasGoogle: boolean;
  googleAvailable: boolean;
}) {
  const router = useRouter();
  const [linkError, setLinkError] = useState<string | null>(null);

  async function connectGoogle() {
    setLinkError(null);
    const { error } = await authClient.linkSocial({ provider: "google", callbackURL: "/account" });
    if (error) setLinkError(error.message ?? "Could not connect Google");
    else router.refresh();
  }

  return (
    <div className="divide-y divide-line">
      <div className="flex flex-wrap items-center justify-between gap-3 pb-5">
        <div>
          <p className="font-medium">Google</p>
          <p className="text-sm text-muted">
            {hasGoogle ? "Connected. You can sign in with Google." : "Sign in with your Google account."}
          </p>
          {linkError && <p role="alert" className="mt-1 text-sm text-danger">{linkError}</p>}
        </div>
        {hasGoogle ? (
          <span className="inline-flex items-center gap-1.5 text-sm text-success">
            <Check className="size-4" /> Connected
          </span>
        ) : (
          <Button variant="secondary" onClick={connectGoogle} disabled={!googleAvailable} title={googleAvailable ? undefined : "Google sign-in is not configured"}>
            Connect Google
          </Button>
        )}
      </div>
      <div className="space-y-4 pt-5">
        <div className="flex items-center gap-2">
          <KeyRound className="size-4 text-muted" />
          <p className="font-medium">Password</p>
        </div>
        <p className="text-sm text-muted">
          {hasPassword
            ? "You can sign in with your email and password."
            : "Add a password to also sign in with your email address."}
        </p>
        {hasPassword ? <ChangePasswordForm /> : <SetPasswordForm />}
      </div>
    </div>
  );
}
