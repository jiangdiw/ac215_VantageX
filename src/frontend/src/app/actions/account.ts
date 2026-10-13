"use server";

import { APIError } from "better-auth/api";
import { revalidatePath } from "next/cache";
import { headers } from "next/headers";
import { z } from "zod";

import { getAuth } from "@/lib/auth";
import { verifySession } from "@/lib/dal";
import { ProfileInput, saveProfile } from "@/lib/profile-store";

import type { ActionState } from "./auth";

export async function updateProfile(_prev: ActionState, formData: FormData): Promise<ActionState> {
  const user = await verifySession();
  if (user.isDemo) return { error: "The demo workspace is shared and read-only." };
  const parsed = ProfileInput.safeParse({
    displayName: formData.get("displayName"),
    xHandle: formData.get("xHandle") ?? "",
    niche: formData.get("niche"),
    topics: formData.get("topics") ?? "",
  });
  if (!parsed.success) return { error: parsed.error.issues[0]?.message ?? "Invalid input" };
  await saveProfile(user.userId, parsed.data);
  revalidatePath("/", "layout");
  return { ok: true };
}

const NewPassword = z
  .object({ password: z.string().min(10, "Use at least 10 characters").max(128), confirm: z.string() })
  .refine((v) => v.password === v.confirm, { message: "Passwords do not match", path: ["confirm"] });

/** Adds email + password sign-in to an account that so far only uses Google (server-only Better Auth API). */
export async function setPassword(_prev: ActionState, formData: FormData): Promise<ActionState> {
  const user = await verifySession();
  if (user.isDemo) return { error: "The demo workspace is read-only." };
  const parsed = NewPassword.safeParse({ password: formData.get("password"), confirm: formData.get("confirm") });
  if (!parsed.success) return { error: parsed.error.issues[0]?.message ?? "Invalid input" };
  try {
    const auth = await getAuth();
    await auth.api.setPassword({ body: { newPassword: parsed.data.password }, headers: await headers() });
  } catch (err) {
    if (err instanceof APIError) return { error: err.message || "Could not set the password" };
    throw err;
  }
  revalidatePath("/account");
  return { ok: true };
}
