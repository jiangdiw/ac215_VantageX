import { NextResponse } from "next/server";

import { readSession } from "@/lib/dal";
import { getTrendSuggestions, TrendsError } from "@/lib/trends";
import { TRENDS_UNAVAILABLE } from "@/lib/trends-contract";

/**
 * GET /api/trends -> TrendSuggestions: the trend model's top names right now (signed-in users only).
 * The browser never calls the trend API directly; this route does, server-side, and caches the answer.
 */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  try {
    return NextResponse.json(await getTrendSuggestions());
  } catch (err) {
    if (err instanceof TrendsError) {
      // The detail (network error, upstream status) goes to the server log only, like the live search route.
      console.error("trend suggestions failed:", err.message);
      return NextResponse.json({ error: TRENDS_UNAVAILABLE }, { status: 502 });
    }
    throw err;
  }
}
