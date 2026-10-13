"use server";

import { redirect } from "next/navigation";
import { z } from "zod";

import { createSession, deleteSession } from "@/lib/session";

export type SignInState = { error?: string } | undefined;

/** Only allow same-site relative paths as post-login targets (no open redirects). */
function safeNext(value: FormDataEntryValue | null): string {
  const next = typeof value === "string" ? value : "";
  return next.startsWith("/") && !next.startsWith("//") ? next : "/overview";
}

export async function signInDemo(formData: FormData) {
  await createSession({ userId: "demo", name: "Demo researcher", email: null, workspace: "demo", method: "demo" });
  redirect(safeNext(formData.get("next")));
}

const DevSignIn = z.object({
  name: z.string().trim().min(1, "Enter your name").max(60),
  email: z.email("Enter a valid email").trim().toLowerCase(),
});

/** Development sign-in by name + email, no password. Disabled unless AUTH_DEV_LOGIN=true. */
export async function signInDev(_prev: SignInState, formData: FormData): Promise<SignInState> {
  if (process.env.AUTH_DEV_LOGIN !== "true") {
    return { error: "Email sign-in is disabled on this deployment." };
  }
  const parsed = DevSignIn.safeParse({ name: formData.get("name"), email: formData.get("email") });
  if (!parsed.success) {
    return { error: parsed.error.issues[0]?.message ?? "Invalid input" };
  }
  const { name, email } = parsed.data;
  await createSession({ userId: `dev:${email}`, name, email, workspace: "personal", method: "dev" });
  redirect(safeNext(formData.get("next")));
}

export async function signOut() {
  await deleteSession();
  redirect("/signin");
}
