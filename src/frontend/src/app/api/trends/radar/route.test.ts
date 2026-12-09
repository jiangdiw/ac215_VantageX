import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { TrendsError } from "@/lib/trends";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), getTrendRadar: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/trends", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/trends")>()),
  getTrendRadar: mocks.getTrendRadar,
}));

const { GET } = await import("./route");
const { TRENDS_UNAVAILABLE } = await import("@/lib/trends-contract");

const req = (query = "") => new NextRequest(`http://app/api/trends/radar${query}`);

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
});

// GET /api/trends/radar: the overview's trend radar. Isolation tests (session and trend client faked).
describe("GET /api/trends/radar", () => {
  // Isolation test: GET answers 401 without a session and does not call the trend API.
  // Why: the trend API is only reachable through server routes, for signed-in users.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET(req())).status).toBe(401);
    expect(mocks.getTrendRadar).not.toHaveBeenCalled();
  });

  // Isolation test: GET defaults to "all", passes a known platform through, and rejects an unknown one with 400.
  // Why: the platform picker sends ?source=; anything else must not reach the trend API.
  it("validates the platform", async () => {
    mocks.getTrendRadar.mockResolvedValue({ mode: "demo", as_of_week: "demo", source: "all", weeks: [], items: [] });
    expect((await GET(req())).status).toBe(200);
    expect(mocks.getTrendRadar).toHaveBeenLastCalledWith("all");
    await GET(req("?source=github"));
    expect(mocks.getTrendRadar).toHaveBeenLastCalledWith("github");
    expect((await GET(req("?source=bluesky"))).status).toBe(400);
    expect(mocks.getTrendRadar).toHaveBeenCalledTimes(2);
  });

  // Isolation test: GET maps a TrendsError to 502 with a plain message and logs the detail on the server.
  // Why: a trend-service outage must not break the overview or leak internal addresses to the browser.
  it("maps trend-service failures to 502 without leaking details", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getTrendRadar.mockRejectedValueOnce(new TrendsError("Trend service unreachable: 10.0.0.5"));
    const res = await GET(req());
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ error: TRENDS_UNAVAILABLE });
    expect(log).toHaveBeenCalledWith("trend radar failed:", "Trend service unreachable: 10.0.0.5");
    log.mockRestore();
  });
});
