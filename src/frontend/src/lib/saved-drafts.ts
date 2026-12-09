import "server-only";

import { and, desc, eq } from "drizzle-orm";

import { getDb } from "@/db";
import { savedDraft } from "@/db/schema";

import type { SavedDraft } from "./saved-drafts-contract";

export async function listSavedDrafts(userId: string, limit = 20): Promise<SavedDraft[]> {
  const db = await getDb();
  const rows = await db
    .select({ id: savedDraft.id, text: savedDraft.text, idea: savedDraft.idea, createdAt: savedDraft.createdAt })
    .from(savedDraft)
    .where(eq(savedDraft.userId, userId))
    .orderBy(desc(savedDraft.createdAt))
    .limit(limit);
  return rows.map((r) => ({ ...r, createdAt: r.createdAt.toISOString() }));
}

export async function saveDraft(userId: string, input: { text: string; idea: string }): Promise<SavedDraft> {
  const db = await getDb();
  const [row] = await db
    .insert(savedDraft)
    .values({ userId, text: input.text, idea: input.idea })
    .returning({ id: savedDraft.id, text: savedDraft.text, idea: savedDraft.idea, createdAt: savedDraft.createdAt });
  return { ...row, createdAt: row.createdAt.toISOString() };
}

/** True when a row was removed; the user id in the condition keeps other users' drafts out of reach. */
export async function deleteSavedDraft(userId: string, id: string): Promise<boolean> {
  const db = await getDb();
  const rows = await db
    .delete(savedDraft)
    .where(and(eq(savedDraft.id, id), eq(savedDraft.userId, userId)))
    .returning({ id: savedDraft.id });
  return rows.length > 0;
}
