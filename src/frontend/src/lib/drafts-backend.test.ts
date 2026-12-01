import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DraftRequest } from "./drafts-contract";
import { MAX_SOURCE_CHARS } from "./materials-contract";
import { BackendError } from "./retrieval";

const publishableTexts = vi.fn();
vi.mock("./materials", () => ({ publishableTexts: (...args: unknown[]) => publishableTexts(...args) }));

const { generateDrafts } = await import("./drafts");

const USER = "user-1";
const REQ = DraftRequest.parse({ idea: "LLM judges disagree with humans", n: 1, context_k: 1, material_ids: ["m-1"] });

/** A valid live DraftResponse whose draft mentions the evidence author and whose evidence names them. */
function liveDrafts() {
  return {
    mode: "live",
    model: "claude-test",
    data_version: "v9",
    drafts: [
      {
        id: "d1",
        text: "Inspired by @alice_ai and @me_myself.",
        rationale: "Format follows @alice_ai.",
        evidence_post_ids: ["p1"],
        evidence_source_ids: ["m-1"],
        score: 0.1,
      },
    ],
    evidence: {
      posts: [
        {
          post_id: "p1",
          author: "alice_ai",
          author_followers: 3,
          created_at: "2026-01-01T00:00:00Z",
          text: "Synthetic post.",
          similarity: 0.8,
          y: null,
          likes: 0,
          reposts: 0,
          replies: 0,
          quotes: 0,
          url: "https://bsky.app/x",
        },
      ],
      sources: [{ material_id: "m-1", title: "Notes", chars: 10 }],
    },
  };
}

/** Replaces global fetch with a mock answering `body` with HTTP `status`. */
function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

beforeEach(() => publishableTexts.mockReset());
afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

// generateDrafts(): live drafts via {BACKEND_URL}/draft with the user's publishable sources, or demo drafts.
// Isolation tests (fetch and the materials store faked).
describe("generateDrafts", () => {
  // Isolation test: generateDrafts returns demo drafts and reads no sources when BACKEND_URL is unset.
  // Why: the app must work without the ML backend or a Claude key.
  it("falls back to demo drafts without a backend", async () => {
    vi.stubEnv("BACKEND_URL", "");
    const res = await generateDrafts(REQ, USER);
    expect(res.mode).toBe("demo");
    expect(publishableTexts).not.toHaveBeenCalled();
  });

  // Isolation test: generateDrafts sends the idea and the caller's publishable sources, cut to the budget, to /draft.
  // Why: only owner-scoped publishable text may reach the model, and the total must stay within MAX_SOURCE_CHARS.
  it("sends the caller's sources and reports which were cut", async () => {
    vi.stubEnv("BACKEND_URL", "http://ml.internal:8000");
    publishableTexts.mockResolvedValue([
      { material_id: "m-1", title: "Long", text: "x".repeat(MAX_SOURCE_CHARS) },
      { material_id: "m-2", title: "Also long", text: "y".repeat(MAX_SOURCE_CHARS) },
    ]);
    const fetchMock = stubFetch(200, liveDrafts());
    const res = await generateDrafts(REQ, USER);

    expect(publishableTexts).toHaveBeenCalledWith(USER, ["m-1"]);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [URL, RequestInit];
    expect(String(url)).toBe("http://ml.internal:8000/draft");
    const sent = JSON.parse(String(init.body)) as { idea: string; n: number; context_k: number; sources: { text: string }[] };
    expect(sent).toMatchObject({ idea: REQ.idea, n: 1, context_k: 1 });
    expect(sent.sources.reduce((n, s) => n + s.text.length, 0)).toBeLessThanOrEqual(MAX_SOURCE_CHARS);
    expect(res.sources_cut).toEqual(["Long", "Also long"]);
  });

  // Isolation test: generateDrafts masks the evidence author in draft text and rationale but keeps other mentions.
  // Why: privacy rule - peer authors are anonymized, while people the user chose to mention stay as written.
  it("anonymizes evidence authors", async () => {
    vi.stubEnv("BACKEND_URL", "http://ml.internal:8000");
    publishableTexts.mockResolvedValue([]);
    stubFetch(200, liveDrafts());
    const res = await generateDrafts(REQ, USER);

    expect(res.drafts[0].text).toBe("Inspired by @a***i and @me_myself.");
    expect(res.drafts[0].rationale).toBe("Format follows @a***i.");
    expect(res.evidence.posts[0]).toMatchObject({ author: "a***i", url: null });
  });

  // Isolation test: generateDrafts turns a network failure, an HTTP error and a malformed body into BackendError.
  // Why: the drafts route maps BackendError to 502 with a readable message instead of a 500.
  it("wraps backend failures in BackendError", async () => {
    vi.stubEnv("BACKEND_URL", "http://ml.internal:8000");
    publishableTexts.mockResolvedValue([]);
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("timeout"))));
    await expect(generateDrafts(REQ, USER)).rejects.toThrow(new BackendError("Draft service unreachable: timeout"));

    stubFetch(500, {});
    await expect(generateDrafts(REQ, USER)).rejects.toThrow("Draft service returned 500");

    stubFetch(200, { drafts: "nope" });
    await expect(generateDrafts(REQ, USER)).rejects.toThrow("Draft service returned an unexpected response");
  });
});
