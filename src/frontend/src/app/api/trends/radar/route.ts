import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { getTrendRadar, TrendsError } from "@/lib/trends";
import { RadarSource, TRENDS_UNAVAILABLE } from "@/lib/trends-contract";

/**
 * GET /api/trends/radar?source=all|arxiv|hackernews|github|huggingface -> TrendRadar: the trend model's top names on
 * that platform with their weekly counts (signed-in users only). Like GET /api/trends, the browser never calls the
 * trend API directly.
 */
export async function GET(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  const source = RadarSource.safeParse(request.nextUrl.searchParams.get("source") ?? "all");
  if (!source.success) return NextResponse.json({ error: "Unknown source" }, { status: 400 });
  try {
    return NextResponse.json(await getTrendRadar(source.data));
  } catch (err) {
    if (err instanceof TrendsError) {
      console.error("trend radar failed:", err.message);
      return NextResponse.json({ error: TRENDS_UNAVAILABLE }, { status: 502 });
    }
    throw err;
  }
}
