import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";

import { BlueskyError, login } from "@/lib/bluesky-api";
import { readSession } from "@/lib/dal";
import { countPublishedPosts, deleteBlueskyAccount, getBlueskyStatus, saveBlueskyAccount } from "@/lib/bluesky-store";

const Connect = z.object({
  identifier: z.string().trim().min(3, "Enter your Bluesky handle, e.g. you.bsky.social").max(253),
  appPassword: z.string().trim().min(10, "Paste the app password from Bluesky settings").max(64),
});

/** GET /api/bluesky -> whether the signed-in user has connected a Bluesky account, and how many posts they published (no secrets). */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  const [status, published] = await Promise.all([getBlueskyStatus(user.userId), countPublishedPosts(user.userId)]);
  return NextResponse.json({ ...status, published });
}

/**
 * PUT /api/bluesky {identifier, appPassword} -> connects the account after Bluesky accepts the login.
 * The app password is encrypted before it is stored; it is never returned.
 */
export async function PUT(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 });

  let body: unknown;
  try {
    body = await request.json();
  } catch {
    return NextResponse.json({ error: "Body must be JSON" }, { status: 400 });
  }
  const parsed = Connect.safeParse(body);
  if (!parsed.success) {
    return NextResponse.json({ error: parsed.error.issues[0]?.message ?? "Invalid request" }, { status: 400 });
  }

  try {
    const session = await login(parsed.data.identifier, parsed.data.appPassword);
    await saveBlueskyAccount(user.userId, { handle: session.handle, did: session.did, appPassword: parsed.data.appPassword });
    return NextResponse.json({ connected: true, handle: session.handle });
  } catch (err) {
    if (err instanceof BlueskyError) {
      console.error("bluesky connect failed:", err.detail);
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}

/** DELETE /api/bluesky -> removes the stored Bluesky connection. Published posts stay on Bluesky. */
export async function DELETE() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 });
  await deleteBlueskyAccount(user.userId);
  return NextResponse.json({ connected: false, handle: null });
}
