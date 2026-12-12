import { NextResponse } from "next/server";

import { postUrl } from "@/lib/bluesky-api";
import { listPublishedPosts } from "@/lib/bluesky-store";
import { readSession } from "@/lib/dal";

/** GET /api/bluesky/posts -> the user's most recent posts published from the workspace, with their Bluesky addresses. */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  const rows = await listPublishedPosts(user.userId);
  return NextResponse.json({
    posts: rows.map((r) => ({
      id: r.id,
      text: r.text,
      url: postUrl(r.handle, r.uri),
      createdAt: r.createdAt.toISOString(),
    })),
  });
}
