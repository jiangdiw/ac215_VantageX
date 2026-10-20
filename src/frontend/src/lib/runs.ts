/** The user's stored retrieval and draft runs (tables retrieval_run, draft_run), for history and the dashboard. */
import "server-only";

import { and, avg, count, desc, eq, sql } from "drizzle-orm";

import { getDb } from "@/db";
import { draftRun, retrievalRun } from "@/db/schema";

import { anonymizeDraft } from "./anonymize";
import { Draft } from "./drafts-contract";

export type DraftRunSummary = {
  id: string;
  idea: string;
  createdAt: string;
  model: string | null;
  mode: string;
  drafts: number;
};

export type DraftRunDetail = DraftRunSummary & {
  dataVersion: string | null;
  contextK: number;
  drafts: number;
  items: Draft[];
};

export async function listDraftRuns(userId: string, limit = 8): Promise<DraftRunSummary[]> {
  const db = await getDb();
  const rows = await db
    .select({
      id: draftRun.id,
      idea: draftRun.idea,
      createdAt: draftRun.createdAt,
      model: draftRun.model,
      mode: draftRun.mode,
      drafts: sql<number>`jsonb_array_length(${draftRun.drafts})`,
    })
    .from(draftRun)
    .where(eq(draftRun.userId, userId))
    .orderBy(desc(draftRun.createdAt))
    .limit(limit);
  return rows.map((r) => ({ ...r, createdAt: r.createdAt.toISOString(), drafts: Number(r.drafts) }));
}

export async function getDraftRun(userId: string, id: string): Promise<DraftRunDetail | null> {
  if (!/^[0-9a-f-]{36}$/i.test(id)) return null;
  const db = await getDb();
  const [row] = await db
    .select()
    .from(draftRun)
    .where(and(eq(draftRun.id, id), eq(draftRun.userId, userId)))
    .limit(1);
  if (!row) return null;
  const items = Draft.array().safeParse(row.drafts);
  const request = (row.request ?? {}) as { context_k?: number };
  return {
    id: row.id,
    idea: row.idea,
    createdAt: row.createdAt.toISOString(),
    model: row.model,
    mode: row.mode,
    dataVersion: row.dataVersion,
    contextK: request.context_k ?? 5,
    drafts: items.success ? items.data.length : 0,
    // Runs stored before authors were anonymized may name peer authors in their rationales.
    items: items.success ? items.data.map((d) => anonymizeDraft(d)) : [],
  };
}

export type UsageStats = { ideasChecked: number; draftRuns: number; draftsWritten: number; avgKnn: number | null };

export async function usageStats(userId: string): Promise<UsageStats> {
  const db = await getDb();
  const [[r], [d]] = await Promise.all([
    db
      .select({ n: count(), knn: avg(retrievalRun.knnValue) })
      .from(retrievalRun)
      .where(eq(retrievalRun.userId, userId)),
    db
      .select({ n: count(), drafts: sql<number>`coalesce(sum(jsonb_array_length(${draftRun.drafts})), 0)` })
      .from(draftRun)
      .where(eq(draftRun.userId, userId)),
  ]);
  return {
    ideasChecked: Number(r?.n ?? 0),
    draftRuns: Number(d?.n ?? 0),
    draftsWritten: Number(d?.drafts ?? 0),
    avgKnn: r?.knn === null || r?.knn === undefined ? null : Number(r.knn),
  };
}
