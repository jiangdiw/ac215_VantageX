import { NextResponse, type NextRequest } from "next/server";

import { getDb } from "@/db";
import { retrievalRun } from "@/db/schema";
import { readSession } from "@/lib/dal";
import { RetrieveRequest } from "@/lib/retrieval-contract";
import { BackendError, retrieve } from "@/lib/retrieval";

/** POST /api/retrieve  {query, k?} -> RetrieveResponse. Signed-in users only; every run is stored in retrieval_run. */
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
    const result = await retrieve(parsed.data);
    const db = await getDb();
    await db.insert(retrievalRun).values({
      userId: user.userId,
      query: result.query,
      k: result.k,
      mode: result.mode,
      dataVersion: result.data_version,
      knnValue: result.knn.value,
      results: result.results,
    });
    return NextResponse.json(result);
  } catch (err) {
    if (err instanceof BackendError) {
      return NextResponse.json({ error: err.message }, { status: 502 });
    }
    throw err;
  }
}
