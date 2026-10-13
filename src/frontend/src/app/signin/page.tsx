import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { AgentMark, Card } from "@/components/ui";

import { DemoSignInButton, DevSignInForm } from "./forms";

export const metadata: Metadata = { title: "Sign in" };

async function DevSignIn() {
  await connection(); // read the flag at request time, not at build time
  if (process.env.AUTH_DEV_LOGIN !== "true") return null;
  return (
    <>
      <div className="my-6 flex items-center gap-3 text-xs text-subtle">
        <span className="h-px flex-1 bg-line" />
        or use your email (development)
        <span className="h-px flex-1 bg-line" />
      </div>
      <DevSignInForm />
    </>
  );
}

export default function SignInPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4 py-12">
      <Card className="w-full max-w-sm p-8">
        <div className="flex items-center gap-2.5">
          <AgentMark size={26} />
          <span className="text-lg font-semibold">VantageX</span>
        </div>
        <h1 className="mt-8 text-2xl font-semibold tracking-tight">Sign in to your workspace</h1>
        <p className="mt-2 text-sm text-muted">
          See which of your ideas resonate with researchers like you, backed by evidence from their posts.
        </p>
        <div className="mt-8">
          <Suspense>
            <DemoSignInButton />
          </Suspense>
          <Suspense>
            <DevSignIn />
          </Suspense>
        </div>
        <p className="mt-8 text-xs leading-relaxed text-subtle">
          The demo workspace uses synthetic data and needs no account. Google sign-in comes with the hosted deployment.
        </p>
      </Card>
    </main>
  );
}
