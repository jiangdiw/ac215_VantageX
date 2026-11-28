import { NextResponse, type NextRequest } from "next/server";

import { RetrieveRequest, type RetrieveResponse, type RetrievedPost } from "@/lib/retrieval-contract";
import { readSession } from "@/lib/dal";

const PDS = process.env.BSKY_PDS_URL ?? "https://bsky.social";
const TIMEOUT_MS = 8000;

type BskyPostView = {
  uri: string;
  author: { handle: string; displayName?: string };
  record: { text?: string; createdAt?: string };
  likeCount?: number;
  repostCount?: number;
  replyCount?: number;
  quoteCount?: number;
};

/** Bluesky searchPosts needs an authenticated session. Credentials come from the server environment only. */
async function accessJwt(identifier: string, password: string): Promise<string> {
  const res = await fetch(`${PDS}/xrpc/com.atproto.server.createSession`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ identifier, password }),
    signal: AbortSignal.timeout(TIMEOUT_MS),
  });
  if (!res.ok) throw new Error(`Bluesky login failed (${res.status})`);
  const json = (await res.json()) as { accessJwt?: string };
  if (!json.accessJwt) throw new Error("Bluesky login returned no token");
  return json.accessJwt;
}

function toPost(v: BskyPostView): RetrievedPost {
  const rkey = v.uri.split("/").pop() ?? "";
  return {
    post_id: v.uri,
    author: v.author.handle,
    author_followers: null,
    created_at: v.record.createdAt ?? new Date(0).toISOString(),
    text: v.record.text ?? "",
    // Live results are not scored against the researcher index: no similarity, no baseline.
    similarity: 0,
    y: null,
    likes: v.likeCount ?? 0,
    reposts: v.repostCount ?? 0,
    replies: v.replyCount ?? 0,
    quotes: v.quoteCount ?? 0,
    url: `https://bsky.app/profile/${v.author.handle}/post/${rkey}`,
    media: [],
    quoted: null,
  };
}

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
  const identifier = process.env.BSKY_IDENTIFIER;
  const password = process.env.BSKY_APP_PASSWORD;
  if (!identifier || !password) {
    return NextResponse.json({ error: "Live Bluesky search is not configured" }, { status: 503 });
  }
  const { query, k } = parsed.data;
  try {
    const jwt = await accessJwt(identifier, password);
    const url = new URL(`${PDS}/xrpc/app.bsky.feed.searchPosts`);
    url.searchParams.set("q", query);
    url.searchParams.set("limit", String(k));
    url.searchParams.set("sort", "top");
    const res = await fetch(url, {
      headers: { authorization: `Bearer ${jwt}` },
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
    if (!res.ok) throw new Error(`Bluesky search failed (${res.status})`);
    const json = (await res.json()) as { posts?: BskyPostView[] };
    const result: RetrieveResponse = {
      mode: "live",
      query,
      k,
      data_version: "bluesky-live",
      results: (json.posts ?? []).slice(0, k).map(toPost),
      knn: { value: null, n_used: 0 },
    };
    return NextResponse.json(result);
  } catch (err) {
    return NextResponse.json({ error: (err as Error).message }, { status: 502 });
  }
}
