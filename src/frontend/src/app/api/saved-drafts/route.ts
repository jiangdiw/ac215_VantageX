import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { SavedDraftInput } from "@/lib/saved-drafts-contract";
import { listSavedDrafts, saveDraft } from "@/lib/saved-drafts";

/** GET /api/saved-drafts -> the signed-in user's saved drafts, newest first. */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  return NextResponse.json({ drafts: await listSavedDrafts(user.userId) });
}

/** POST /api/saved-drafts {text, idea} -> the saved draft (201). */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 });
  const parsed = SavedDraftInput.safeParse(await request.json().catch(() => null));
  if (!parsed.success) {
    return NextResponse.json({ error: parsed.error.issues[0]?.message ?? "Invalid request" }, { status: 400 });
  }
  return NextResponse.json(await saveDraft(user.userId, parsed.data), { status: 201 });
}
