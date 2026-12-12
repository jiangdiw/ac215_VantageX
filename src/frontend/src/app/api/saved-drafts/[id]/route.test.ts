import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), deleteSavedDraft: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/saved-drafts", () => ({ deleteSavedDraft: mocks.deleteSavedDraft }));

const { DELETE } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };
const ID = "3f1c2a7e-8b4d-4c9a-9e2f-1a2b3c4d5e6f";

function ctx(id: string) {
  return { params: Promise.resolve({ id }) } as unknown as RouteContext<"/api/saved-drafts/[id]">;
}
const request = new NextRequest("http://localhost/api/saved-drafts/x", { method: "DELETE" });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
});

describe("DELETE /api/saved-drafts/:id", () => {
  // Isolation test: deleting needs a session and is refused for the demo workspace.
  // Why: only the owner may remove their drafts.
  it("requires a session and refuses the demo workspace", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await DELETE(request, ctx(ID))).status).toBe(401);
    mocks.readSession.mockResolvedValue({ ...USER, isDemo: true });
    expect((await DELETE(request, ctx(ID))).status).toBe(403);
    expect(mocks.deleteSavedDraft).not.toHaveBeenCalled();
  });

  // Isolation test: a malformed id is 404 without touching the database.
  // Why: an invalid id cannot match any draft, and should not reach the query.
  it("answers 404 for a malformed id", async () => {
    expect((await DELETE(request, ctx("not-an-id"))).status).toBe(404);
    expect(mocks.deleteSavedDraft).not.toHaveBeenCalled();
  });

  // Isolation test: a draft the user owns is removed with 204; another user's draft gives 404.
  // Why: deletion is scoped to the session user.
  it("removes the user's own draft and answers 404 otherwise", async () => {
    mocks.deleteSavedDraft.mockResolvedValueOnce(true);
    expect((await DELETE(request, ctx(ID))).status).toBe(204);
    expect(mocks.deleteSavedDraft).toHaveBeenCalledWith("u1", ID);

    mocks.deleteSavedDraft.mockResolvedValueOnce(false);
    expect((await DELETE(request, ctx(ID))).status).toBe(404);
  });
});
