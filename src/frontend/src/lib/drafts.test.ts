import { describe, expect, it } from "vitest";

import { DraftRequest, DraftResponse } from "./drafts-contract";
import { demoDrafts } from "./drafts";

describe("demo drafts", () => {
  it("returns n drafts that satisfy the API contract", () => {
    const res = demoDrafts(DraftRequest.parse({ idea: "LLM judges disagree with humans on 3 of 8 tasks", n: 3 }));
    expect(DraftResponse.parse(res)).toEqual(res);
    expect(res.mode).toBe("demo");
    expect(res.drafts).toHaveLength(3);
    expect(new Set(res.drafts.map((d) => d.id)).size).toBe(3);
    for (const d of res.drafts) {
      expect(d.text.length).toBeLessThanOrEqual(280);
      expect(d.evidence_post_ids.length).toBeLessThanOrEqual(5);
      expect(d.score).toBeNull();
    }
  });

  it("applies request defaults and limits", () => {
    expect(DraftRequest.parse({ idea: "A sufficiently long idea" })).toMatchObject({ n: 3, context_k: 5, material_ids: [] });
    expect(DraftRequest.safeParse({ idea: "short" }).success).toBe(false);
    expect(DraftRequest.safeParse({ idea: "A sufficiently long idea", n: 9 }).success).toBe(false);
  });
});
