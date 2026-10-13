/** User profiles in Postgres (table `profile`), keyed by user id. */
import "server-only";

import { eq } from "drizzle-orm";
import { z } from "zod";

import { getDb } from "@/db";
import { profile } from "@/db/schema";

export const NICHES = ["ai_ml_research", "product", "indie_builder", "other"] as const;

export const ProfileInput = z.object({
  displayName: z.string().trim().min(1, "Enter a display name").max(60),
  xHandle: z
    .string()
    .trim()
    .transform((v) => v.replace(/^@/, ""))
    .refine((v) => v === "" || /^[A-Za-z0-9_]{1,15}$/.test(v), "Use 1-15 letters, numbers or underscores"),
  niche: z.enum(NICHES),
  topics: z.string().trim().max(280),
});
export type ProfileInput = z.infer<typeof ProfileInput>;

export type Profile = ProfileInput & { updatedAt: string | null };

/** The stored profile, or defaults derived from the account name. */
export async function getProfile(userId: string, name: string): Promise<Profile> {
  const db = await getDb();
  const [row] = await db.select().from(profile).where(eq(profile.userId, userId)).limit(1);
  if (!row) return { displayName: name, xHandle: "", niche: "ai_ml_research", topics: "", updatedAt: null };
  const niche = (NICHES as readonly string[]).includes(row.niche) ? (row.niche as Profile["niche"]) : "other";
  return { displayName: row.displayName, xHandle: row.xHandle, niche, topics: row.topics, updatedAt: row.updatedAt.toISOString() };
}

export async function saveProfile(userId: string, input: ProfileInput): Promise<void> {
  const db = await getDb();
  await db
    .insert(profile)
    .values({ userId, ...input })
    .onConflictDoUpdate({ target: profile.userId, set: { ...input, updatedAt: new Date() } });
}
