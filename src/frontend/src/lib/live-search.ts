/**
 * Live Bluesky search: a keyword search over public posts, run with the server's own Bluesky account.
 * Results carry no similarity score and no baseline. Errors shown to users are plain language; the
 * technical detail (HTTP status, network error) goes to `LiveSearchError.detail` for the server log only.
 */
import type { RetrieveResponse, RetrievedPost } from "./retrieval-contract";

export const LIVE_UNAVAILABLE = "Live Bluesky search is unavailable right now.";

export class LiveSearchError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, detail: string) {
    super(LIVE_UNAVAILABLE);
    this.name = "LiveSearchError";
    this.status = status;
    this.detail = detail;
  }
}

type FetchLike = (input: string | URL, init?: RequestInit) => Promise<Response>;

export type LiveSearchOptions = {
  identifier?: string;
  password?: string;
  pds?: string;
  fetch?: FetchLike;
  timeoutMs?: number;
};

type BskyPostView = {
  uri: string;
  author: { handle: string };
  record: { text?: string; createdAt?: string };
  likeCount?: number;
  repostCount?: number;
  replyCount?: number;
  quoteCount?: number;
};

export function toPost(v: BskyPostView): RetrievedPost {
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

/** Logs in with the app password, runs searchPosts (sort "top") and maps the hits to the retrieval shape. */
export async function liveSearch(
  req: { query: string; k: number },
  opts: LiveSearchOptions,
): Promise<RetrieveResponse> {
  const { identifier, password } = opts;
  if (!identifier || !password) {
    throw new LiveSearchError(503, "BSKY_IDENTIFIER or BSKY_APP_PASSWORD is not set");
  }
  const pds = opts.pds ?? "https://bsky.social";
  const doFetch: FetchLike = opts.fetch ?? fetch;
  const timeoutMs = opts.timeoutMs ?? 8000;
  try {
    const session = await doFetch(`${pds}/xrpc/com.atproto.server.createSession`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ identifier, password }),
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!session.ok) throw new LiveSearchError(502, `Bluesky login returned HTTP ${session.status}`);
    const { accessJwt } = (await session.json()) as { accessJwt?: string };
    if (!accessJwt) throw new LiveSearchError(502, "Bluesky login returned no token");

    const url = new URL(`${pds}/xrpc/app.bsky.feed.searchPosts`);
    url.searchParams.set("q", req.query);
    url.searchParams.set("limit", String(req.k));
    url.searchParams.set("sort", "top");
    const res = await doFetch(url, {
      headers: { authorization: `Bearer ${accessJwt}` },
      signal: AbortSignal.timeout(timeoutMs),
    });
    if (!res.ok) throw new LiveSearchError(502, `Bluesky search returned HTTP ${res.status}`);
    const json = (await res.json()) as { posts?: BskyPostView[] };
    return {
      mode: "live",
      query: req.query,
      k: req.k,
      data_version: "bluesky-live",
      results: (json.posts ?? []).slice(0, req.k).map(toPost),
      knn: { value: null, n_used: 0 },
    };
  } catch (err) {
    if (err instanceof LiveSearchError) throw err;
    throw new LiveSearchError(502, err instanceof Error ? err.message : String(err));
  }
}
