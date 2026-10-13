import { NextResponse, type NextRequest } from "next/server";

import { RetrieveRequest } from "@/lib/retrieval-contract";
import { BackendError, retrieve } from "@/lib/retrieval";
import { readSession } from "@/lib/session";

/** POST /api/retrieve  {query, k?} -> RetrieveResponse. Signed-in users only. */
export async function POST(request: NextRequest) {
  if (!(await readSession())) {
    return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  }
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
    return NextResponse.json(await retrieve(parsed.data));
  } catch (err) {
    if (err instanceof BackendError) {
      return NextResponse.json({ error: err.message }, { status: 502 });
    }
    throw err;
  }
}
