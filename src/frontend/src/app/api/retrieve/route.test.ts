import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeDb } from "@/test/fake-db";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), retrieve: vi.fn(), getDb: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/retrieval", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/retrieval")>()),
  retrieve: mocks.retrieve,
}));
vi.mock("@/db", () => ({ getDb: mocks.getDb }));

const { BackendError } = await import("@/lib/retrieval");
const { POST } = await import("./route");

const RESULT = { mode: "demo", query: "llm judges", k: 5, data_version: "v1", results: [{ post_id: "p1" }], knn: { value: 0.4, n_used: 3 } };

/** A POST /api/retrieve request with `body` as its raw or JSON body. */
function post(body: unknown): NextRequest {
  return new NextRequest("http://localhost/api/retrieve", { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue({ userId: "u1", isDemo: false });
});

// POST /api/retrieve: similar peer posts for an idea, stored per user. Isolation tests (session, retrieval and database faked).
describe("POST /api/retrieve", () => {
  // Isolation test: POST answers 401 without a session.
  // Why: retrieval runs are stored per user and hit the ML backend; anonymous callers are refused.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await POST(post({ query: "llm judges" }))).status).toBe(401);
    expect(mocks.retrieve).not.toHaveBeenCalled();
  });

  // Isolation test: POST answers 400 for a body that is not JSON, a query under 3 characters and k over 20.
  // Why: input validation keeps junk and oversized requests away from the backend.
  it("validates the request", async () => {
    expect((await POST(post("nope"))).status).toBe(400);
    const res = await POST(post({ query: "ab" }));
    expect(res.status).toBe(400);
    expect((await res.json()).error).toBe("Describe your idea in a few words");
    expect((await POST(post({ query: "llm judges", k: 21 }))).status).toBe(400);
    expect(mocks.retrieve).not.toHaveBeenCalled();
  });

  // Isolation test: POST returns the retrieval and stores it in retrieval_run with the caller's id and kNN value.
  // Why: every retrieval must be stored so the evidence shown to a user is reproducible.
  it("returns and stores the run", async () => {
    mocks.retrieve.mockResolvedValue(RESULT);
    const fake = fakeDb([undefined]);
    mocks.getDb.mockResolvedValue(fake.db);

    const res = await POST(post({ query: " llm judges " }));
    expect(await res.json()).toEqual(RESULT);
    expect(mocks.retrieve).toHaveBeenCalledWith({ query: "llm judges", k: 5 });
    expect(fake.args(0, "values")[0]).toEqual({
      userId: "u1",
      query: "llm judges",
      k: 5,
      mode: "demo",
      dataVersion: "v1",
      knnValue: 0.4,
      results: RESULT.results,
    });
  });

  // Isolation test: POST maps a BackendError to 502 and rethrows other errors.
  // Why: a backend outage must give the page a readable error, while unknown errors stay server-side.
  it("maps backend failures to 502", async () => {
    mocks.retrieve.mockRejectedValueOnce(new BackendError("Retrieval service returned 500"));
    const res = await POST(post({ query: "llm judges" }));
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ error: "Retrieval service returned 500" });

    mocks.retrieve.mockRejectedValueOnce(new TypeError("bug"));
    await expect(POST(post({ query: "llm judges" }))).rejects.toThrow("bug");
  });
});
