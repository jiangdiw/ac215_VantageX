"use server";

import { revalidatePath } from "next/cache";

import { verifySession } from "@/lib/dal";
import { ProfileInput, profileStore } from "@/lib/profile-store";

export type ProfileState = { ok?: boolean; error?: string } | undefined;

export async function updateProfile(_prev: ProfileState, formData: FormData): Promise<ProfileState> {
  const session = await verifySession();
  if (session.workspace === "demo") {
    return { error: "The demo workspace is shared and read-only." };
  }
  const parsed = ProfileInput.safeParse({
    displayName: formData.get("displayName"),
    xHandle: formData.get("xHandle") ?? "",
    niche: formData.get("niche"),
    topics: formData.get("topics") ?? "",
  });
  if (!parsed.success) {
    return { error: parsed.error.issues[0]?.message ?? "Invalid input" };
  }
  await profileStore().save(session.userId, parsed.data);
  revalidatePath("/", "layout");
  return { ok: true };
}
