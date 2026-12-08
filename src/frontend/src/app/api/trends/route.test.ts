import { beforeEach, describe, expect, it, vi } from "vitest";

import { TrendsError } from "@/lib/trends";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), getTrendSuggestions: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/trends", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/trends")>()),
  getTrendSuggestions: mocks.getTrendSuggestions,
}));

const { GET } = await import("./route");
const { TRENDS_UNAVAILABLE } = await import("@/lib/trends-contract");

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
});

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
});
