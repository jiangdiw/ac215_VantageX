import { describe, expect, it } from "vitest";

import { RetrievedPost, RetrieveRequest, RetrieveResponse } from "./retrieval-contract";
import { cosine, demoRetrieve, knnFeature, tokens } from "./retrieval-demo";

// Demo retrieval (retrieval-demo.ts): offline search over bundled synthetic posts, used when no backend is set.
describe("demo retrieval", () => {
  // What: demoRetrieve(k=3) returns 3 results that pass the RetrieveResponse schema, mode 'demo', sorted by similarity.
  // Why: the demo must return the same shape as the real API so the UI works without a backend.
  it("returns k results that satisfy the API contract", () => {
    const res = demoRetrieve(RetrieveRequest.parse({ query: "LLM-as-judge reliability", k: 3 }));
    expect(RetrieveResponse.parse(res)).toEqual(res);
    expect(res.mode).toBe("demo");
    expect(res.results).toHaveLength(3);
    expect(res.results[0].similarity).toBeGreaterThan(0);
    const sims = res.results.map((r) => r.similarity);
    expect([...sims].sort((a, b) => b - a)).toEqual(sims);
  });

  // What: two calls with the same request return identical results.
  // Why: stable demo output for demos and tests (ties are broken by post_id).
  it("is deterministic", () => {
    const req = RetrieveRequest.parse({ query: "retrieval augmented generation", k: 5 });
    expect(demoRetrieve(req)).toEqual(demoRetrieve(req));
  });

  // What: cosine over token sets - same words in another order/case score ~1, no shared words score 0.
  // Why: sanity check of the ranking similarity (case-insensitive, stopwords like 'and' ignored).
  it("scores token overlap with cosine similarity", () => {
    expect(cosine(tokens("reward hacking rlhf"), tokens("RLHF and reward hacking"))).toBeCloseTo(1);
    expect(cosine(tokens("vision"), tokens("language"))).toBe(0);
  });

  // What: knnFeature averages labels y weighted by similarity (+1, -1 at 0.5 -> 0), skips y=null and similarity 0.
  // Why: this kNN feature feeds the engagement score; unlabeled or unrelated posts must not skew it.
  it("weights knn by similarity and skips unlabeled posts", () => {
    expect(knnFeature([{ similarity: 0.5, y: 1 }, { similarity: 0.5, y: -1 }, { similarity: 0.9, y: null }])).toEqual({
      value: 0,
      n_used: 2,
    });
    expect(knnFeature([{ similarity: 0, y: 1 }])).toEqual({ value: null, n_used: 0 });
  });

  // What: RetrievedPost.parse fills media=[], quoted=null for old payloads and parses video/photo media + quoted posts.
  // Why: backward compatibility with backends from before media support, plus the new rich-post format.
  it("accepts posts with media and a quoted post, and older responses without them", () => {
    const base = demoRetrieve(RetrieveRequest.parse({ query: "reward hacking", k: 1 })).results[0];
    const old: Record<string, unknown> = { ...base };
    delete old.media; // as returned by a backend from before media support
    delete old.quoted;
    expect(RetrievedPost.parse(old)).toMatchObject({ media: [], quoted: null });
    const rich = RetrievedPost.parse({
      ...old,
      media: [{ type: "video", url: "https://pbs.twimg.com/thumb.jpg", duration_ms: 57000 }],
      quoted: { post_id: "9", author: "dave_nlp", text: "Quoted text", media: [{ type: "photo", url: "https://pbs.twimg.com/a.jpg" }] },
    });
    expect(rich.media[0]).toEqual({ type: "video", url: "https://pbs.twimg.com/thumb.jpg", width: null, height: null, duration_ms: 57000 });
    expect(rich.quoted?.media[0].type).toBe("photo");
  });

  // What: a 2-character query ('ab') fails RetrieveRequest validation (minimum is 3).
  // Why: input validation - near-empty queries give meaningless results and waste backend calls.
  it("rejects too-short queries", () => {
    expect(RetrieveRequest.safeParse({ query: "ab" }).success).toBe(false);
  });
});
