import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MaterialError } from "@/lib/material-error";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), updateMaterial: vi.fn(), deleteMaterial: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/materials", async () => ({
  MaterialError: (await import("@/lib/material-error")).MaterialError,
  updateMaterial: mocks.updateMaterial,
  deleteMaterial: mocks.deleteMaterial,
}));

const { DELETE, PATCH } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };
const ID = "11111111-2222-4333-8444-555555555555";
type Ctx = Parameters<typeof PATCH>[1];

/** The route context Next.js passes for /api/materials/:id. */
const ctx = (id: string) => ({ params: Promise.resolve({ id }) }) as unknown as Ctx;

/** A PATCH request with `body` as its (JSON or raw) body. */
function patch(body: unknown): NextRequest {
  return new NextRequest(`http://localhost/api/materials/${ID}`, {
    method: "PATCH",
    body: typeof body === "string" ? body : JSON.stringify(body),
  });
}

const del = () => new NextRequest(`http://localhost/api/materials/${ID}`, { method: "DELETE" });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
});

// PATCH and DELETE /api/materials/:id: change a source's permission or remove it. Isolation tests (session and store faked).
describe("/api/materials/:id", () => {
  // Isolation test: PATCH and DELETE answer 401 without a session and 403 for the demo account.
  // Why: only signed-in owners may change sources; the shared demo workspace is read-only.
  it("rejects anonymous and demo callers", async () => {
    mocks.readSession.mockResolvedValueOnce(null).mockResolvedValueOnce({ ...USER, isDemo: true });
    expect((await PATCH(patch({ permission: "internal" }), ctx(ID))).status).toBe(401);
    expect((await DELETE(del(), ctx(ID))).status).toBe(403);
    expect(mocks.updateMaterial).not.toHaveBeenCalled();
    expect(mocks.deleteMaterial).not.toHaveBeenCalled();
  });

  // Isolation test: PATCH answers 400 for a body that is not JSON or has an unknown permission.
  // Why: input validation - only publishable/internal may be stored.
  it("validates the PATCH body", async () => {
    expect((await PATCH(patch("not json"), ctx(ID))).status).toBe(400);
    expect((await PATCH(patch({ permission: "public" }), ctx(ID))).status).toBe(400);
  });

  // Isolation test: PATCH updates the source as the signed-in user and returns it.
  // Why: the owner id must come from the session, never from the request.
  it("updates the caller's source", async () => {
    mocks.updateMaterial.mockResolvedValue({ material_id: ID, permission: "internal" });
    const res = await PATCH(patch({ permission: "internal" }), ctx(ID));
    expect(res.status).toBe(200);
    expect(mocks.updateMaterial).toHaveBeenCalledWith("u1", ID, "internal");
    expect(await res.json()).toEqual({ material_id: ID, permission: "internal" });
  });

  // Isolation test: PATCH and DELETE answer 404 when the store reports the source missing (or someone else's).
  // Why: ownership rule - other users' sources look exactly like missing ones.
  it("answers 404 for a source the caller does not own", async () => {
    mocks.updateMaterial.mockRejectedValue(new MaterialError(404, "Source not found"));
    mocks.deleteMaterial.mockRejectedValue(new MaterialError(404, "Source not found"));
    expect((await PATCH(patch({ permission: "internal" }), ctx(ID))).status).toBe(404);
    const res = await DELETE(del(), ctx(ID));
    expect(res.status).toBe(404);
    expect(await res.json()).toEqual({ error: "Source not found" });
  });

  // Isolation test: DELETE removes the caller's source and answers 204 with no body.
  // Why: the library removes the row on 204; the owner id must come from the session.
  it("deletes the caller's source", async () => {
    mocks.deleteMaterial.mockResolvedValue(undefined);
    const res = await DELETE(del(), ctx(ID));
    expect(res.status).toBe(204);
    expect(mocks.deleteMaterial).toHaveBeenCalledWith("u1", ID);
  });

  // Isolation test: DELETE rethrows errors that are not MaterialError.
  // Why: unexpected failures must not be reported to the browser with internal messages.
  it("rethrows unexpected errors", async () => {
    mocks.deleteMaterial.mockRejectedValue(new Error("db down"));
    await expect(DELETE(del(), ctx(ID))).rejects.toThrow("db down");
  });
});
