import { beforeEach, describe, expect, it, vi } from "vitest";

import { TrendsError } from "@/lib/trends";

const mocks = vi.hoisted(() => ({
  readSession: vi.fn(),
  getCurrentUser: vi.fn(),
  getTrendSuggestions: vi.fn(),
  getTrendsForUser: vi.fn(),
}));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession, getCurrentUser: mocks.getCurrentUser }));
vi.mock("@/lib/for-you", () => ({ getTrendsForUser: mocks.getTrendsForUser }));
vi.mock("@/lib/trends", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/trends")>()),
  getTrendSuggestions: mocks.getTrendSuggestions,
}));

const { GET } = await import("./route");
const { TRENDS_UNAVAILABLE } = await import("@/lib/trends-contract");

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
  mocks.getCurrentUser.mockResolvedValue({ userId: "u1", profile: { topics: "evals" } });
  mocks.getTrendsForUser.mockResolvedValue({ items: [] });
});

/** A suggestion as getTrendSuggestions returns it. */
const sug = (name: string) => ({ name, display: name.toUpperCase(), score: 0.5, sources: [], reason: null });

// GET /api/trends: trend suggestions for the ideas page. Isolation tests (session and trend client faked).
describe("GET /api/trends", () => {
  // Isolation test: GET answers 401 without a session and does not call the trend API.
  // Why: the trend API is only reachable through this server route, for signed-in users.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect(mocks.getTrendSuggestions).not.toHaveBeenCalled();
  });

  // Isolation test: GET returns the suggestions as JSON.
  // Why: the ideas page renders this response directly.
  it("returns the suggestions", async () => {
    mocks.getTrendSuggestions.mockResolvedValue({ mode: "demo", as_of_week: null, items: [] });
    expect(await (await GET()).json()).toEqual({ mode: "demo", as_of_week: null, items: [] });
  });

  // Isolation test: GET maps a TrendsError to 502 with a plain message, logs the detail on the server, and rethrows
  // other errors.
  // Why: a trend-service outage must not break the ideas page; internal details (network errors, upstream status,
  // service addresses) stay in the server log, and unknown errors must not be disguised as outages.
  it("maps trend-service failures to 502 without leaking details", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getTrendSuggestions.mockRejectedValueOnce(new TrendsError("Trend service unreachable: connect ECONNREFUSED 10.0.0.5"));
    const res = await GET();
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ error: TRENDS_UNAVAILABLE });
    expect(log).toHaveBeenCalledWith("trend suggestions failed:", "Trend service unreachable: connect ECONNREFUSED 10.0.0.5");
    log.mockRestore();

    mocks.getTrendSuggestions.mockRejectedValueOnce(new Error("bug"));
    await expect(GET()).rejects.toThrow("bug");
  });

  // Isolation test: names found in the user's sources come first, marked with where they were found, then the
  // model's general top names fill the row without repeats; if matching fails the general row is returned.
  // Why: the ideas page should start from trends that touch the user's own work, but must never lose the row.
  it("puts the user's own trends first", async () => {
    mocks.getTrendSuggestions.mockResolvedValue({ mode: "live", as_of_week: "2026-11-09", items: [sug("a"), sug("b"), sug("c")] });
    mocks.getTrendsForUser.mockResolvedValueOnce({
      items: [{ ...sug("c"), since: null, matches: [{ kind: "source", title: "Paper", material_id: "m1", count: 2 }] }],
    });
    const body = await (await GET()).json();
    expect(mocks.getTrendsForUser).toHaveBeenCalledWith("u1", "evals");
    expect(body.items.map((s: { name: string }) => s.name)).toEqual(["c", "a", "b"]);
    expect(body.items[0].match).toBe("Paper (2×)");
    expect(body.items[0].since).toBeUndefined();

    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getTrendsForUser.mockRejectedValueOnce(new Error("db down"));
    expect((await (await GET()).json()).items.map((s: { name: string }) => s.name)).toEqual(["a", "b", "c"]);
    log.mockRestore();
  });
});

