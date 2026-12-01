import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), getDraftRun: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/runs", () => ({ getDraftRun: mocks.getDraftRun }));

const { GET } = await import("./route");

type Ctx = Parameters<typeof GET>[1];
/** The route context Next.js passes for /api/drafts/:id. */
const ctx = (id: string) => ({ params: Promise.resolve({ id }) }) as unknown as Ctx;
const req = () => new NextRequest("http://localhost/api/drafts/r1");

beforeEach(() => vi.clearAllMocks());

// GET /api/drafts/:id: one stored draft run. Isolation tests (session and run store faked).
describe("GET /api/drafts/:id", () => {
  // Isolation test: GET answers 401 without a session and does not look up the run.
  // Why: draft history is private to each user.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET(req(), ctx("r1"))).status).toBe(401);
    expect(mocks.getDraftRun).not.toHaveBeenCalled();
  });

  // Isolation test: GET looks the run up for the session user and answers 404 when it is missing or not theirs.
  // Why: ownership rule - the user id comes from the session, and others' runs look like missing ones.
  it("answers 404 for a run the caller does not own", async () => {
    mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
    mocks.getDraftRun.mockResolvedValue(null);
    expect((await GET(req(), ctx("r1"))).status).toBe(404);
    expect(mocks.getDraftRun).toHaveBeenCalledWith("u1", "r1");
  });

  // Isolation test: GET returns the stored run as JSON.
  // Why: the history detail page renders this response.
  it("returns the run", async () => {
    mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
    mocks.getDraftRun.mockResolvedValue({ id: "r1", items: [] });
    const res = await GET(req(), ctx("r1"));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ id: "r1", items: [] });
  });
});
