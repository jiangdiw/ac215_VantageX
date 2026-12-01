"use server";

import { APIError } from "better-auth/api";
import { headers } from "next/headers";
import { redirect } from "next/navigation";

import { DEMO_EMAIL, getAuth } from "@/lib/auth";

export type ActionState = { ok?: boolean; error?: string } | undefined;

const SAME_SITE = "https://vantagex.invalid";

/**
 * Only allow same-site relative paths as post-login targets (no open redirects). Browsers read "/\\host" like
 * "//host" and drop tabs and newlines, so backslashes and control characters are refused too, and the result is
 * re-parsed against a placeholder origin to make sure it cannot leave the site.
 */
function safeNext(value: FormDataEntryValue | null): string {
  const next = typeof value === "string" ? value : "";
  if (!next.startsWith("/") || next.startsWith("//") || /[\\\u0000-\u001f\u007f]/.test(next)) return "/overview";
  const url = new URL(next, SAME_SITE);
  return url.origin === SAME_SITE ? url.pathname + url.search + url.hash : "/overview";
}

/** Signs into the shared, read-only demo account (exists when DEMO_USER_PASSWORD is configured and seeded). */
export async function signInDemo(_prev: ActionState, formData: FormData): Promise<ActionState> {
  const password = process.env.DEMO_USER_PASSWORD;
  if (!password) return { error: "The demo workspace is not configured on this deployment." };
  try {
    const auth = await getAuth();
    await auth.api.signInEmail({ body: { email: DEMO_EMAIL, password }, headers: await headers() });
  } catch (err) {
    if (err instanceof APIError) return { error: "The demo workspace is unavailable. Run the demo seed script." };
    throw err;
  }
  redirect(safeNext(formData.get("next")));
}

export async function signOut() {
  const auth = await getAuth();
  await auth.api.signOut({ headers: await headers() });
  redirect("/signin");
}
