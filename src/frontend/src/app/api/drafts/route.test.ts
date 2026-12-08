import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { BackendError } from "@/lib/retrieval";
import { fakeDb } from "@/test/fake-db";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), generateDrafts: vi.fn(), listDraftRuns: vi.fn(), getDb: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/drafts", () => ({ generateDrafts: mocks.generateDrafts }));
vi.mock("@/lib/runs", () => ({ listDraftRuns: mocks.listDraftRuns }));
vi.mock("@/db", () => ({ getDb: mocks.getDb }));

const { GET, POST } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };
const RESULT = { mode: "demo", model: null, data_version: "v1", drafts: [{ id: "d1" }], evidence: { posts: [], sources: [] }, sources_cut: [] };

/** A POST /api/drafts request with `body` as its raw or JSON body. */
function post(body: unknown): NextRequest {
  return new NextRequest("http://localhost/api/drafts", { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
});

// GET/POST /api/drafts: draft history and draft generation. Isolation tests (session, generator and database faked).
describe("/api/drafts", () => {
  // Isolation test: GET and POST answer 401 without a session, without generating or storing anything.
  // Why: drafting costs LLM calls and stores history per user; anonymous callers must be refused.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect((await POST(post({ idea: "A sufficiently long idea" }))).status).toBe(401);
    expect(mocks.generateDrafts).not.toHaveBeenCalled();
  });

  // Isolation test: GET returns the caller's recent draft runs.
  // Why: history must be loaded for the session user only.
  it("lists the caller's runs", async () => {
    mocks.listDraftRuns.mockResolvedValue([{ id: "r1" }]);
    expect(await (await GET()).json()).toEqual({ runs: [{ id: "r1" }] });
    expect(mocks.listDraftRuns).toHaveBeenCalledWith("u1");
  });

  // Isolation test: POST answers 400 for a body that is not JSON and for an idea that is too short.
  // Why: input validation before any (costly) model call.
  it("validates the request", async () => {
    expect(await (await POST(post("{oops"))).json()).toEqual({ error: "Body must be JSON" });
    const res = await POST(post({ idea: "short" }));
    expect(res.status).toBe(400);
    expect((await res.json()).error).toBe("Describe the idea in at least a sentence");
    expect(mocks.generateDrafts).not.toHaveBeenCalled();
  });

  // Isolation test: POST generates drafts for the caller, stores the run in draft_run and returns its id.
  // Why: every run must be stored (owner, request, drafts) so history and evaluation are reproducible.
  it("stores the run and returns its id", async () => {
    mocks.generateDrafts.mockResolvedValue(RESULT);
    const fake = fakeDb([[{ id: "run-1" }]]);
    mocks.getDb.mockResolvedValue(fake.db);

    const res = await POST(post({ idea: "  A sufficiently long idea  ", n: 1 }));
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ ...RESULT, run_id: "run-1" });
    expect(mocks.generateDrafts).toHaveBeenCalledWith({ idea: "A sufficiently long idea", n: 1, context_k: 5, material_ids: [] }, "u1");
    expect(fake.args(0, "values")[0]).toMatchObject({
      userId: "u1",
      idea: "A sufficiently long idea",
      mode: "demo",
      model: null,
      dataVersion: "v1",
      drafts: RESULT.drafts,
    });
  });

  // Isolation test: POST maps a BackendError to 502 with its message and rethrows other errors.
  // Why: an ML-service outage must show a readable error; unknown errors must not leak details.
  it("maps backend failures to 502", async () => {
    mocks.generateDrafts.mockRejectedValueOnce(new BackendError("Draft service returned 500"));
    const res = await POST(post({ idea: "A sufficiently long idea" }));
    expect(res.status).toBe(502);
    expect(await res.json()).toEqual({ error: "Draft service returned 500" });

    mocks.generateDrafts.mockRejectedValueOnce(new Error("boom"));
    await expect(POST(post({ idea: "A sufficiently long idea" }))).rejects.toThrow("boom");
  });
});
