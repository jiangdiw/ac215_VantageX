import { NextResponse } from "next/server";

import { getCurrentUser, readSession } from "@/lib/dal";
import { getTrendsForUser } from "@/lib/for-you";
import { matchSummary } from "@/lib/trend-match";
import { getTrendSuggestions, SUGGESTION_COUNT, TrendsError } from "@/lib/trends";
import { TRENDS_UNAVAILABLE, type TrendSuggestion, type TrendSuggestions } from "@/lib/trends-contract";

/**
 * Put the user's own trends first: names found in their sources or topics (marked with `match`), then the model's
 * general top names, without repeats, SUGGESTION_COUNT in all. If matching fails the general list is returned as is.
 */
async function personalize(general: TrendSuggestions): Promise<TrendSuggestions> {
  try {
    const user = await getCurrentUser();
    const fy = await getTrendsForUser(user.userId, user.profile.topics);
    const mine: TrendSuggestion[] = fy.items.map(({ matches, since, ...s }) => (void since, { ...s, match: matchSummary(matches) }));
    const seen = new Set<string>();
    const items = [...mine, ...general.items].filter((s) => !seen.has(s.name) && seen.add(s.name)).slice(0, SUGGESTION_COUNT);
    return { ...general, items };
  } catch (err) {
    console.error("personalized trends failed:", (err as Error).message);
    return general;
  }
}

/**
 * GET /api/trends -> TrendSuggestions: the trend model's top names right now, the user's own matches first
 * (signed-in users only).
 * The browser never calls the trend API directly; this route does, server-side, and caches the answer.
 */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  try {
    return NextResponse.json(await personalize(await getTrendSuggestions()));
  } catch (err) {
    if (err instanceof TrendsError) {
      // The detail (network error, upstream status) goes to the server log only, like the live search route.
      console.error("trend suggestions failed:", err.message);
      return NextResponse.json({ error: TRENDS_UNAVAILABLE }, { status: 502 });
    }
    throw err;
  }
}
