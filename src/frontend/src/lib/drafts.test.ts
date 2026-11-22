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

describe("draft response contract", () => {
  const draft = { id: "d1", text: "A post.", rationale: "Why.", evidence_post_ids: [], score: null };
  const base = { mode: "live", model: null, data_version: "v1", drafts: [draft], evidence: { posts: [] } };

  it("accepts responses and stored runs that predate sources", () => {
    const res = DraftResponse.parse(base);
    expect(res.evidence.sources).toEqual([]);
    expect(res.sources_cut).toEqual([]);
    expect(res.drafts[0].evidence_source_ids).toEqual([]);
  });

  it("still reads stored runs from before sources, which carried excerpt ids", () => {
    const res = DraftResponse.parse({ ...base, drafts: [{ ...draft, evidence_chunk_ids: ["c1"] }], evidence: { posts: [], chunks: [] } });
    expect(res.drafts[0]).not.toHaveProperty("evidence_chunk_ids");
    expect(res.drafts[0].evidence_source_ids).toEqual([]);
  });

  it("carries the sources a draft relies on", () => {
    const res = DraftResponse.parse({
      ...base,
      drafts: [{ ...draft, evidence_source_ids: ["m-1"] }],
      evidence: { posts: [], sources: [{ material_id: "m-1", title: "Lab notes", chars: 1234 }] },
    });
    expect(res.drafts[0].evidence_source_ids).toEqual(["m-1"]);
    expect(res.evidence.sources[0].title).toBe("Lab notes");
  });
});
