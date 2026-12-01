import { describe, expect, it } from "vitest";

import { DraftRequest, DraftResponse } from "./drafts-contract";
import { demoDrafts } from "./drafts";

// Demo drafts (drafts.ts) and DraftRequest validation: offline draft generation used without a backend/LLM.
describe("demo drafts", () => {
  // What: demoDrafts with n=3 gives 3 schema-valid drafts with unique ids, <=280 chars, <=5 evidence posts, score null.
  // Why: demo output must match the real API contract and the post length limit.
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

  // What: DraftRequest defaults n=3, context_k=5, material_ids=[]; rejects ideas under 10 chars and n above 8.
  // Why: server-side input validation caps LLM cost and rejects near-empty requests.
  it("applies request defaults and limits", () => {
    expect(DraftRequest.parse({ idea: "A sufficiently long idea" })).toMatchObject({ n: 3, context_k: 5, material_ids: [] });
    expect(DraftRequest.safeParse({ idea: "short" }).success).toBe(false);
    expect(DraftRequest.safeParse({ idea: "A sufficiently long idea", n: 9 }).success).toBe(false);
  });
});

// DraftResponse schema: backward compatibility of stored draft runs and references to uploaded sources.
describe("draft response contract", () => {
  const draft = { id: "d1", text: "A post.", rationale: "Why.", evidence_post_ids: [], score: null };
  const base = { mode: "live", model: null, data_version: "v1", drafts: [draft], evidence: { posts: [] } };

  // What: a response without sources, sources_cut or evidence_source_ids parses with those fields defaulted to [].
  // Why: runs saved before the materials feature must still load in the history page.
  it("accepts responses and stored runs that predate sources", () => {
    const res = DraftResponse.parse(base);
    expect(res.evidence.sources).toEqual([]);
    expect(res.sources_cut).toEqual([]);
    expect(res.drafts[0].evidence_source_ids).toEqual([]);
  });

  // What: legacy evidence_chunk_ids / chunks fields are dropped and evidence_source_ids defaults to [].
  // Why: older stored runs used excerpt (chunk) ids; they must still parse after the rename to sources.
  it("still reads stored runs from before sources, which carried excerpt ids", () => {
    const res = DraftResponse.parse({ ...base, drafts: [{ ...draft, evidence_chunk_ids: ["c1"] }], evidence: { posts: [], chunks: [] } });
    expect(res.drafts[0]).not.toHaveProperty("evidence_chunk_ids");
    expect(res.drafts[0].evidence_source_ids).toEqual([]);
  });

  // What: evidence_source_ids ['m-1'] and the source's title survive parsing.
  // Why: the UI shows which uploaded material each draft relied on.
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
