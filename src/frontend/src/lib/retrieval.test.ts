import { afterEach, describe, expect, it, vi } from "vitest";

import { BackendError, retrieve } from "./retrieval";
import { RetrieveRequest, type RetrieveResponse } from "./retrieval-contract";

const REQ = RetrieveRequest.parse({ query: "llm judges", k: 2 });

/** A valid live RetrieveResponse with one post by a real-looking handle. */
function liveResponse(): RetrieveResponse {
  return {
    mode: "live",
    query: "llm judges",
    k: 2,
    data_version: "v9",
    knn: { value: 0.3, n_used: 1 },
    results: [
      {
        post_id: "p1",
        author: "alice.bsky.social",
        author_followers: 10,
        created_at: "2026-01-01T00:00:00Z",
        text: "Synthetic post.",
        similarity: 0.9,
        y: 0.2,
        likes: 1,
        reposts: 0,
        replies: 0,
        quotes: 0,
        url: "https://bsky.app/profile/alice/post/1",
        media: [],
        quoted: null,
      },
    ],
  };
}

/** Replaces global fetch with a mock answering `body` with HTTP `status`. */
function stubFetch(status: number, body: unknown) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

// retrieve(): live retrieval via BACKEND_URL or bundled demo data, always anonymized. Isolation tests (fetch faked).
describe("retrieve", () => {
  // Isolation test: retrieve answers from the bundled demo data when BACKEND_URL is not set, without any fetch.
  // Why: the app (and graders) must run with no backend or credentials.
  it("uses demo data without a backend", async () => {
    vi.stubEnv("BACKEND_URL", "");
    const fetchMock = stubFetch(500, {});
    const res = await retrieve(REQ);
    expect(res.mode).toBe("demo");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  // Isolation test: retrieve posts the request to {BACKEND_URL}/retrieve and masks authors and post links.
  // Why: privacy rule - real handles and links to peer posts must never reach the browser or stored runs.
  it("calls the backend and anonymizes the results", async () => {
    vi.stubEnv("BACKEND_URL", "http://ml.internal:8000");
    const fetchMock = stubFetch(200, liveResponse());
    const res = await retrieve(REQ);

    const [url, init] = fetchMock.mock.calls[0] as unknown as [URL, RequestInit];
    expect(String(url)).toBe("http://ml.internal:8000/retrieve");
    expect(JSON.parse(String(init.body))).toEqual({ query: "llm judges", k: 2 });
    expect(res.results[0].author).toBe("a***l");
    expect(res.results[0].url).toBeNull();
  });

  // Isolation test: retrieve turns a network failure, an HTTP error and a malformed body into BackendError.
  // Why: route handlers map BackendError to 502; any other error type would surface as an opaque 500.
  it("wraps backend failures in BackendError", async () => {
    vi.stubEnv("BACKEND_URL", "http://ml.internal:8000");
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new Error("ECONNREFUSED"))));
    await expect(retrieve(REQ)).rejects.toThrow(new BackendError("Retrieval service unreachable: ECONNREFUSED"));

    stubFetch(503, {});
    await expect(retrieve(REQ)).rejects.toThrow("Retrieval service returned 503");

    stubFetch(200, { mode: "live" });
    await expect(retrieve(REQ)).rejects.toBeInstanceOf(BackendError);
  });
});
