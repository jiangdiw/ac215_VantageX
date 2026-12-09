import { NextResponse } from "next/server";
import { z } from "zod";

import { readSession } from "@/lib/dal";
import { deleteSavedDraft } from "@/lib/saved-drafts";

/** DELETE /api/saved-drafts/:id -> 204, or 404 when the draft is not the user's. */
export async function DELETE(_request: Request, ctx: RouteContext<"/api/saved-drafts/[id]">) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 });
  const { id } = await ctx.params;
  if (!z.string().uuid().safeParse(id).success) return NextResponse.json({ error: "Not found" }, { status: 404 });
  const removed = await deleteSavedDraft(user.userId, id);
  return removed ? new NextResponse(null, { status: 204 }) : NextResponse.json({ error: "Not found" }, { status: 404 });
}
