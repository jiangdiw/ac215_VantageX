import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LIVE_UNAVAILABLE, LiveSearchError } from "@/lib/live-search";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), liveSearch: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/live-search", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/live-search")>()),
  liveSearch: mocks.liveSearch,
}));

const { POST } = await import("./route");

/** A POST /api/search/live request with `body` as its raw or JSON body. */
function post(body: unknown): NextRequest {
  return new NextRequest("http://localhost/api/search/live", { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
});
afterEach(() => vi.unstubAllEnvs());

// POST /api/search/live: live Bluesky keyword search. Isolation tests (session and Bluesky client faked).
describe("POST /api/search/live", () => {
  // Isolation test: POST answers 401 without a session and never searches.
  // Why: the search runs with the server's own Bluesky account, so it must not be an open proxy.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await POST(post({ query: "llm judges" }))).status).toBe(401);
    expect(mocks.liveSearch).not.toHaveBeenCalled();
  });

  // Isolation test: POST answers 400 for a body that is not JSON and for a too-short query.
  // Why: input validation before any outbound call.
  it("validates the request", async () => {
    expect((await POST(post("nope"))).status).toBe(400);
    expect((await POST(post({ query: "x" }))).status).toBe(400);
  });

  // Isolation test: POST searches with the server's Bluesky credentials from the environment and returns the result.
  // Why: credentials must come from server env vars, never from the request.
  it("searches with the server's credentials", async () => {
    vi.stubEnv("BSKY_IDENTIFIER", "bot.example.test");
    vi.stubEnv("BSKY_APP_PASSWORD", "app-pw-test");
    vi.stubEnv("BSKY_PDS_URL", "https://pds.example.test");
    mocks.liveSearch.mockResolvedValue({ mode: "live", results: [] });
    const res = await POST(post({ query: "llm judges", k: 3 }));
    expect(await res.json()).toEqual({ mode: "live", results: [] });
    expect(mocks.liveSearch).toHaveBeenCalledWith(
      { query: "llm judges", k: 3 },
      { identifier: "bot.example.test", password: "app-pw-test", pds: "https://pds.example.test" },
    );
  });

  // Isolation test: POST answers a LiveSearchError with the plain message and its status, logging the detail server-side.
  // Why: technical details (HTTP status, tokens, hosts) must stay in the server log, not reach the browser.
  it("hides error details from the browser", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => undefined);
    mocks.liveSearch.mockRejectedValue(new LiveSearchError(503, "createSession 401 at pds.example.test"));
    const res = await POST(post({ query: "llm judges" }));
    expect(res.status).toBe(503);
    const body = await res.json();
    expect(body).toEqual({ error: LIVE_UNAVAILABLE });
    expect(JSON.stringify(body)).not.toContain("pds.example.test");
    expect(log).toHaveBeenCalledWith("live search failed:", "createSession 401 at pds.example.test");
    log.mockRestore();
  });

  // Isolation test: POST rethrows errors that are not LiveSearchError.
  // Why: unknown failures must surface as server errors, not as a fake "unavailable" answer.
  it("rethrows unexpected errors", async () => {
    mocks.liveSearch.mockRejectedValue(new Error("bug"));
    await expect(POST(post({ query: "llm judges" }))).rejects.toThrow("bug");
  });
});
