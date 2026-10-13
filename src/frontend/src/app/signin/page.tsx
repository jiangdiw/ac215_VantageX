import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { AgentMark, Card } from "@/components/ui";
import { googleEnabled } from "@/lib/auth";

import { SignInPanel } from "./forms";

export const metadata: Metadata = { title: "Sign in" };

/** Reads deployment config at request time (not baked in at build time). */
async function Panel() {
  await connection();
  return <SignInPanel google={googleEnabled()} demo={Boolean(process.env.DEMO_USER_PASSWORD)} />;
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
          <Suspense fallback={<div className="h-64" />}>
            <Panel />
          </Suspense>
        </div>
      </Card>
    </main>
  );
}
