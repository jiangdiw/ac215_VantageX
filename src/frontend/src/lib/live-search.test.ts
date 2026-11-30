import { describe, expect, it, vi } from "vitest";

import { LIVE_UNAVAILABLE, LiveSearchError, liveSearch } from "./live-search";

/**
 * Fake app-password credentials and a PDS address for the tests. Nothing here reaches the real Bluesky server:
 * every test passes its own fake `fetch`.
 */
const creds = { identifier: "me.bsky.social", password: "app-pass", pds: "https://pds.test" };

/** Builds a fake HTTP response with a JSON body, as the Bluesky API would return it. */
function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

/** A searchPosts hit shaped like the real API, with synthetic handles. */
/**
 * A searchPosts hit with a synthetic handle (user<n>.bsky.social), a post URI ending in r<n>, and
 * engagement counts equal to n (likes), 1 (reposts) and 2 (replies).
 */
function hit(n: number) {
  return {
    uri: `at://did:plc:abc/app.bsky.feed.post/r${n}`,
    author: { handle: `user${n}.bsky.social` },
    record: { text: `post ${n} about Qwen`, createdAt: "2026-11-27T10:00:00.000Z" },
    likeCount: n,
    repostCount: 1,
    replyCount: 2,
    quoteCount: 0,
  };
}

describe("liveSearch", () => {
  /**
   * Checks that with no BSKY_IDENTIFIER or BSKY_APP_PASSWORD, liveSearch fails before any network call.
   * Expects: a LiveSearchError with status 503, the plain user message, a detail naming the missing variable,
   * and fetch never called.
   * Why: a misconfigured server should fail fast and say so in the log, without sending requests that would
   * only fail later.
   */
  it("fails with the plain message and never calls Bluesky when credentials are missing", async () => {
    const fetch = vi.fn();
    const err = await liveSearch({ query: "Qwen", k: 3 }, { fetch }).catch((e) => e);
    expect(err).toBeInstanceOf(LiveSearchError);
    expect(err.status).toBe(503);
    expect(err.message).toBe(LIVE_UNAVAILABLE);
    expect(err.detail).toContain("BSKY_APP_PASSWORD");
    expect(fetch).not.toHaveBeenCalled();
  });

  /**
   * Checks the user-facing text when Bluesky rejects the login with HTTP 401.
   * Expects: the message is exactly the plain sentence and contains no three-digit number; the HTTP status
   * 401 appears only in the detail.
   * Why: the spec says users must not see status codes. The status stays in the log for debugging.
   */
  it("shows a plain message on a failed login, and keeps the HTTP status only in the detail", async () => {
    const fetch = vi.fn(async () => json({ error: "AuthenticationRequired" }, 401));
    const err = await liveSearch({ query: "Qwen", k: 3 }, { ...creds, fetch }).catch((e) => e);
    expect(err.message).toBe(LIVE_UNAVAILABLE);
    expect(err.message).not.toMatch(/\d{3}/);
    expect(err.detail).toContain("HTTP 401");
  });

  /**
   * Checks that a network error (fetch throws a TypeError) gives the same plain message as a login failure.
   * Expects: status 502, the plain message, and the original error text "fetch failed" in the detail.
   * Why: users see one consistent message whatever went wrong, and the real cause is still recorded.
   */
  it("shows the same plain message when the network fails", async () => {
    const fetch = vi.fn(async () => {
      throw new TypeError("fetch failed");
    });
    const err = await liveSearch({ query: "Qwen", k: 3 }, { ...creds, fetch }).catch((e) => e);
    expect(err.status).toBe(502);
    expect(err.message).toBe(LIVE_UNAVAILABLE);
    expect(err.detail).toBe("fetch failed");
  });

  /**
   * Checks the mapping from a searchPosts response to the page's result shape.
   * Setup: login succeeds, and the search returns three hits while the request asks for k = 2.
   * Expects: mode "live", data_version "bluesky-live", exactly two results, and for the first result the post
   * id, author handle, similarity 0, y null, likes, reposts, replies and a bsky.app URL built from the handle and
   * record key. The knn block is { value: null, n_used: 0 }.
   * Why: live results have no score, so the UI must not show one. The link lets the user open the original post.
   */
  it("maps hits to posts with a link, no score and no baseline, and keeps only k of them", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(json({ accessJwt: "t" }))
      .mockResolvedValueOnce(json({ posts: [hit(1), hit(2), hit(3)] }));
    const res = await liveSearch({ query: "Qwen", k: 2 }, { ...creds, fetch });
    expect(res.mode).toBe("live");
    expect(res.data_version).toBe("bluesky-live");
    expect(res.results).toHaveLength(2);
    expect(res.results[0]).toMatchObject({
      post_id: "at://did:plc:abc/app.bsky.feed.post/r1",
      author: "user1.bsky.social",
      similarity: 0,
      y: null,
      likes: 1,
      reposts: 1,
      replies: 2,
      url: "https://bsky.app/profile/user1.bsky.social/post/r1",
    });
    expect(res.knn).toEqual({ value: null, n_used: 0 });
  });

  /**
   * Checks the request that is sent to searchPosts.
   * Setup: query "Qwen3-ASR" with k = 5; login returns the token "t".
   * Expects: the path is /xrpc/app.bsky.feed.searchPosts, q is the query, limit is "5", sort is "top", and the
   * Authorization header is "Bearer t".
   * Why: "top" is the sort we chose for relevance, and a missing token would make Bluesky reject the search.
   */
  it("sends the query, limit, top sort and session token to searchPosts", async () => {
    const fetch = vi
      .fn()
      .mockResolvedValueOnce(json({ accessJwt: "t" }))
      .mockResolvedValueOnce(json({ posts: [] }));
    await liveSearch({ query: "Qwen3-ASR", k: 5 }, { ...creds, fetch });
    const url = new URL(String(fetch.mock.calls[1][0]));
    expect(url.pathname).toBe("/xrpc/app.bsky.feed.searchPosts");
    expect(url.searchParams.get("q")).toBe("Qwen3-ASR");
    expect(url.searchParams.get("limit")).toBe("5");
    expect(url.searchParams.get("sort")).toBe("top");
    expect(fetch.mock.calls[1][1]?.headers).toEqual({ authorization: "Bearer t" });
  });
});
