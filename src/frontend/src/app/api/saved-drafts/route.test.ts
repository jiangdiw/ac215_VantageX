import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), listSavedDrafts: vi.fn(), saveDraft: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/saved-drafts", () => ({ listSavedDrafts: mocks.listSavedDrafts, saveDraft: mocks.saveDraft }));

const { GET, POST } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };

function post(body: unknown): NextRequest {
  return new NextRequest("http://localhost/api/saved-drafts", { method: "POST", body: JSON.stringify(body) });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
});

describe("/api/saved-drafts", () => {
  // Isolation test: both methods answer 401 without a session, and nothing is read or written.
  // Why: saved drafts belong to one user.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect((await POST(post({ text: "A draft" }))).status).toBe(401);
    expect(mocks.saveDraft).not.toHaveBeenCalled();
  });

  // Isolation test: the demo workspace cannot save drafts.
  // Why: the demo account is shared and read-only.
  it("refuses saves from the demo workspace", async () => {
    mocks.readSession.mockResolvedValue({ ...USER, isDemo: true });
    expect((await POST(post({ text: "A draft" }))).status).toBe(403);
    expect(mocks.saveDraft).not.toHaveBeenCalled();
  });

  // Isolation test: an empty draft is refused with a plain message.
  // Why: there is nothing useful to keep in an empty draft.
  it("refuses an empty draft", async () => {
    const res = await POST(post({ text: "   " }));
    expect(res.status).toBe(400);
    expect((await res.json()).error).toBe("Nothing to save");
    expect(mocks.saveDraft).not.toHaveBeenCalled();
  });

  // Isolation test: a valid draft is saved for the signed-in user and returned with status 201.
  // Why: the saved draft must be linked to the session user, not to any id in the request.
  it("saves the draft for the signed-in user", async () => {
    mocks.saveDraft.mockResolvedValue({ id: "d1", text: "A draft", idea: "An idea", createdAt: "2026-12-08T00:00:00.000Z" });
    const res = await POST(post({ text: "A draft", idea: "An idea" }));
    expect(res.status).toBe(201);
    expect(mocks.saveDraft).toHaveBeenCalledWith("u1", { text: "A draft", idea: "An idea" });
  });

  // Isolation test: GET lists the signed-in user's saved drafts.
  // Why: the history card reads only the caller's drafts.
  it("lists the caller's drafts", async () => {
    mocks.listSavedDrafts.mockResolvedValue([{ id: "d1" }]);
    expect(await (await GET()).json()).toEqual({ drafts: [{ id: "d1" }] });
    expect(mocks.listSavedDrafts).toHaveBeenCalledWith("u1");
  });
});
