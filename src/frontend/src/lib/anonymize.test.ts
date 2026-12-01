import { describe, expect, it } from "vitest";

import { anonymizeDraft, anonymizeDrafts, anonymizeRetrieval, maskHandle } from "./anonymize";
import type { DraftResponse } from "./drafts-contract";
import { RetrievedPost } from "./retrieval-contract";

const post = (author: string, post_id = "1") =>
  RetrievedPost.parse({
    post_id,
    author,
    author_followers: 100,
    created_at: "2026-01-01T00:00:00Z",
    text: "Synthetic post about eval methods.",
    similarity: 0.5,
    y: 0.1,
    likes: 1,
    reposts: 0,
    replies: 0,
    quotes: 0,
    url: `https://bsky.app/profile/${author}/post/${post_id}`,
    media: [{ type: "photo", url: "https://example.com/m.jpg" }],
    quoted: {
      post_id: "2",
      author: "quoted_person",
      author_name: "Quoted Person",
      text: "Synthetic quoted text.",
      url: "https://bsky.app/profile/quoted_person/post/2",
    },
  });

// maskHandle(): masks the social-media handles of peer authors shown in the app (privacy). Unit tests.
describe("maskHandle", () => {
  // Unit test: maskHandle keeps only the first and last character of a handle.
  // 'sample_researcher' -> 's***r' and '@abc' -> 'a***c' (leading @ dropped, always three stars).
  // Why: privacy - authors are not identifiable, and the fixed '***' does not reveal the handle length.
  it("keeps the first and last character", () => {
    expect(maskHandle("sample_researcher")).toBe("s***r");
    expect(maskHandle("@abc")).toBe("a***c");
  });

  // Unit test: maskHandle turns handles of 1-2 characters into the first character plus '*'.
  // 'ab' -> 'a*', 'a' -> 'a*'.
  // Why: edge case - the normal first+last rule would reveal the whole short handle.
  it("masks very short handles", () => {
    expect(maskHandle("ab")).toBe("a*");
    expect(maskHandle("a")).toBe("a*");
  });
});

// anonymizeRetrieval / anonymizeDrafts / anonymizeDraft: server-side anonymization before data reaches the browser.
// Unit tests.
describe("anonymize", () => {
  // Unit test: anonymizeRetrieval masks post authors and removes names and links while keeping text and media.
  // A retrieved post's author becomes 's***r' with url null; the quoted post's author is masked and its
  // name/url removed.
  // Why: privacy requirement - real handles, display names and links to original posts must never reach the UI.
  it("masks authors and drops names and links, keeping text and media", () => {
    const res = anonymizeRetrieval({
      mode: "live",
      query: "q",
      k: 1,
      data_version: "v",
      results: [post("sample_researcher")],
      knn: { value: null, n_used: 0 },
    });
    const [p] = res.results;
    expect(p).toMatchObject({ author: "s***r", url: null, text: "Synthetic post about eval methods." });
    expect(p.media).toHaveLength(1);
    expect(p.quoted).toMatchObject({ author: "q***n", author_name: null, url: null, text: "Synthetic quoted text." });
  });

  // Unit test: anonymizeDrafts masks evidence handles in draft text and every @mention in rationales.
  // In draft text only evidence authors are masked (case-insensitive: @Sample_Researcher -> @S***r), @my_coauthor
  // stays; evidence posts are anonymized too.
  // Why: the LLM may copy peer handles into output, but handles the user named on purpose must be kept.
  it("masks evidence handles in draft text and every mention in rationales", () => {
    const res: DraftResponse = {
      mode: "live",
      model: null,
      data_version: "v",
      drafts: [
        {
          id: "d1",
          text: "Thanks @Sample_Researcher and @my_coauthor!",
          rationale: "Modeled on @sample_researcher's post and @other_peer's thread.",
          evidence_post_ids: ["1"],
          evidence_source_ids: [],
          score: null,
        },
      ],
      evidence: { posts: [post("sample_researcher")], sources: [] },
      sources_cut: [],
    };
    const out = anonymizeDrafts(res);
    expect(out.drafts[0].text).toBe("Thanks @S***r and @my_coauthor!");
    expect(out.drafts[0].rationale).toBe("Modeled on @s***r's post and @o***r's thread.");
    expect(out.evidence.posts[0]).toMatchObject({ author: "s***r", url: null });
  });

  // Unit test: anonymizeDraft masks @mentions in a stored draft's rationale.
  // 'Like @sample_researcher.' -> 'Like @s***r.'
  // Why: drafts saved in run history are shown again later and must not leak handles.
  it("masks mentions in stored rationales", () => {
    const d = anonymizeDraft({
      id: "d1",
      text: "t",
      rationale: "Like @sample_researcher.",
      evidence_post_ids: [],
      evidence_source_ids: [],
      score: null,
    });
    expect(d.rationale).toBe("Like @s***r.");
  });
});
