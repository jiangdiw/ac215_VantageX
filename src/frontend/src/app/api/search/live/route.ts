import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { LiveSearchError, liveSearch } from "@/lib/live-search";
import { RetrieveRequest } from "@/lib/retrieval-contract";

/** POST /api/search/live  {query, k?} -> RetrieveResponse shape, with live Bluesky posts (unscored). */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Body must be JSON" }, { status: 400 });
  }
  const parsed = RetrieveRequest.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ error: parsed.error.issues[0]?.message ?? "Invalid request" }, { status: 400 });
  }
  try {
    const result = await liveSearch(parsed.data, {
      identifier: process.env.BSKY_IDENTIFIER,
      password: process.env.BSKY_APP_PASSWORD,
      pds: process.env.BSKY_PDS_URL,
    });
    return NextResponse.json(result);
  } catch (err) {
    if (err instanceof LiveSearchError) {
      console.error("live search failed:", err.detail);
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
