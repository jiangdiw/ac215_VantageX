"use client";

import { useSearchParams } from "next/navigation";
import { useActionState } from "react";
import { useFormStatus } from "react-dom";

import { signInDemo, signInDev } from "@/app/actions/auth";
import { Button, Input, Label, Spinner } from "@/components/ui";

function NextField() {
  const next = useSearchParams().get("next") ?? "/overview";
  return <input type="hidden" name="next" value={next} />;
}

function SubmitButton({ children, variant }: { children: React.ReactNode; variant: "primary" | "secondary" }) {
  const { pending } = useFormStatus();
  return (
    <Button type="submit" variant={variant} className="w-full" disabled={pending}>
      {pending && <Spinner />}
      {children}
    </Button>
  );
}

export function DemoSignInButton() {
  return (
    <form action={signInDemo}>
      <NextField />
      <SubmitButton variant="primary">Open the demo workspace</SubmitButton>
    </form>
  );
}

export function DevSignInForm() {
  const [state, action] = useActionState(signInDev, undefined);
  return (
    <form action={action} className="space-y-3">
      <NextField />
      <div className="space-y-1.5">
        <Label htmlFor="name">Name</Label>
        <Input id="name" name="name" autoComplete="name" required />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="email">Email</Label>
        <Input id="email" name="email" type="email" autoComplete="email" required />
      </div>
      {state?.error && (
        <p role="alert" className="text-sm text-danger">
          {state.error}
        </p>
      )}
      <SubmitButton variant="secondary">Continue with email</SubmitButton>
    </form>
  );
}
