import { NextResponse, type NextRequest } from "next/server";

import { getDb } from "@/db";
import { draftRun } from "@/db/schema";
import { readSession } from "@/lib/dal";
import { DraftRequest } from "@/lib/drafts-contract";
import { generateDrafts } from "@/lib/drafts";
import { BackendError } from "@/lib/retrieval";
import { listDraftRuns } from "@/lib/runs";

/** GET /api/drafts -> the signed-in user's recent draft runs (history). */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  return NextResponse.json({ runs: await listDraftRuns(user.userId) });
}

/**
 * POST /api/drafts  {idea, n?, context_k?, material_ids?} -> DraftResponse (+ run_id).
 * Signed-in users only; every run is stored in draft_run.
 */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Body must be JSON" }, { status: 400 });
  }
  const parsed = DraftRequest.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ error: parsed.error.issues[0]?.message ?? "Invalid request" }, { status: 400 });
  }

  try {
    const result = await generateDrafts(parsed.data, user.userId);
    const db = await getDb();
    const [run] = await db
      .insert(draftRun)
      .values({
        userId: user.userId,
        idea: parsed.data.idea,
        mode: result.mode,
        model: result.model,
        dataVersion: result.data_version,
        request: parsed.data,
        drafts: result.drafts,
      })
      .returning({ id: draftRun.id });
    return NextResponse.json({ ...result, run_id: run.id });
  } catch (err) {
    if (err instanceof BackendError) return NextResponse.json({ error: err.message }, { status: 502 });
    throw err;
  }
}
