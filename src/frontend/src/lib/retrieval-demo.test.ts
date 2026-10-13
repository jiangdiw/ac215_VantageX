import { describe, expect, it } from "vitest";

import { RetrieveRequest, RetrieveResponse } from "./retrieval-contract";
import { cosine, demoRetrieve, knnFeature, tokens } from "./retrieval-demo";

describe("demo retrieval", () => {
  it("returns k results that satisfy the API contract", () => {
    const res = demoRetrieve(RetrieveRequest.parse({ query: "LLM-as-judge reliability", k: 3 }));
    expect(RetrieveResponse.parse(res)).toEqual(res);
    expect(res.mode).toBe("demo");
    expect(res.results).toHaveLength(3);
    expect(res.results[0].similarity).toBeGreaterThan(0);
    const sims = res.results.map((r) => r.similarity);
    expect([...sims].sort((a, b) => b - a)).toEqual(sims);
  });

  it("is deterministic", () => {
    const req = RetrieveRequest.parse({ query: "retrieval augmented generation", k: 5 });
    expect(demoRetrieve(req)).toEqual(demoRetrieve(req));
  });

  it("scores token overlap with cosine similarity", () => {
    expect(cosine(tokens("reward hacking rlhf"), tokens("RLHF and reward hacking"))).toBeCloseTo(1);
    expect(cosine(tokens("vision"), tokens("language"))).toBe(0);
  });

  it("weights knn by similarity and skips unlabeled posts", () => {
    expect(knnFeature([{ similarity: 0.5, y: 1 }, { similarity: 0.5, y: -1 }, { similarity: 0.9, y: null }])).toEqual({
      value: 0,
      n_used: 2,
    });
    expect(knnFeature([{ similarity: 0, y: 1 }])).toEqual({ value: null, n_used: 0 });
  });

  it("rejects too-short queries", () => {
    expect(RetrieveRequest.safeParse({ query: "ab" }).success).toBe(false);
  });
});
