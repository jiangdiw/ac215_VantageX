import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { getDraftRun } from "@/lib/runs";

/** GET /api/drafts/:id -> one of the signed-in user's stored draft runs. */
export async function GET(_request: NextRequest, ctx: RouteContext<"/api/drafts/[id]">) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  const run = await getDraftRun(user.userId, (await ctx.params).id);
  if (!run) return NextResponse.json({ error: "Draft run not found" }, { status: 404 });
  return NextResponse.json(run);
}
