import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  readSession: vi.fn(),
  login: vi.fn(),
  getBlueskyStatus: vi.fn(),
  saveBlueskyAccount: vi.fn(),
  deleteBlueskyAccount: vi.fn(),
  countPublishedPosts: vi.fn(),
}));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/bluesky-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/bluesky-api")>()),
  login: mocks.login,
}));
vi.mock("@/lib/bluesky-store", () => ({
  getBlueskyStatus: mocks.getBlueskyStatus,
  saveBlueskyAccount: mocks.saveBlueskyAccount,
  deleteBlueskyAccount: mocks.deleteBlueskyAccount,
  countPublishedPosts: mocks.countPublishedPosts,
}));

const { GET, PUT, DELETE } = await import("./route");
const { BlueskyError, REJECTED_LOGIN } = await import("@/lib/bluesky-api");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };

function put(body: unknown): NextRequest {
  return new NextRequest("http://localhost/api/bluesky", { method: "PUT", body: JSON.stringify(body) });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("/api/bluesky", () => {
  // Isolation test: every method answers 401 without a session, and nothing is read or written.
  // Why: the Bluesky connection belongs to a signed-in user.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect((await PUT(put({ identifier: "ada.bsky.social", appPassword: "abcd-efgh-ijkl-mnop" }))).status).toBe(401);
    expect((await DELETE()).status).toBe(401);
    expect(mocks.login).not.toHaveBeenCalled();
    expect(mocks.saveBlueskyAccount).not.toHaveBeenCalled();
  });

  // Isolation test: the demo workspace is read-only for connecting and disconnecting.
  // Why: the demo account is shared; nobody should connect a real Bluesky account to it.
  it("refuses changes from the demo workspace", async () => {
    mocks.readSession.mockResolvedValue({ ...USER, isDemo: true });
    expect((await PUT(put({ identifier: "ada.bsky.social", appPassword: "abcd-efgh-ijkl-mnop" }))).status).toBe(403);
    expect((await DELETE()).status).toBe(403);
    expect(mocks.saveBlueskyAccount).not.toHaveBeenCalled();
  });

  // Isolation test: GET reports the connection as handle and flag only.
  // Why: the browser must be able to show the account without ever receiving the password.
  it("reports the connection without secrets", async () => {
    mocks.getBlueskyStatus.mockResolvedValue({ connected: true, handle: "ada.bsky.social" });
    mocks.countPublishedPosts.mockResolvedValue(2);
    expect(await (await GET()).json()).toEqual({ connected: true, handle: "ada.bsky.social", published: 2 });
    expect(mocks.getBlueskyStatus).toHaveBeenCalledWith("u1");
  });

  // Isolation test: a valid connection is saved only after Bluesky accepts the login.
  // Why: an unverified password must never be stored.
  it("connects after Bluesky accepts the login", async () => {
    mocks.login.mockResolvedValue({ did: "did:plc:abc", handle: "ada.bsky.social", accessJwt: "jwt", pds: "https://bsky.social" });
    const res = await PUT(put({ identifier: "ada.bsky.social", appPassword: "abcd-efgh-ijkl-mnop" }));
    expect(await res.json()).toEqual({ connected: true, handle: "ada.bsky.social" });
    expect(mocks.saveBlueskyAccount).toHaveBeenCalledWith("u1", {
      handle: "ada.bsky.social",
      did: "did:plc:abc",
      appPassword: "abcd-efgh-ijkl-mnop",
    });
  });

  // Isolation test: a refused login shows Bluesky's plain message, stores nothing and logs the detail.
  // Why: a wrong app password should be fixed by the user, and the server log should explain why.
  it("shows a refused login and stores nothing", async () => {
    mocks.login.mockRejectedValue(new BlueskyError(400, REJECTED_LOGIN, "createSession 401"));
    const res = await PUT(put({ identifier: "ada.bsky.social", appPassword: "wrong-pass-1234" }));
    expect(res.status).toBe(400);
    expect(await res.json()).toEqual({ error: REJECTED_LOGIN });
    expect(mocks.saveBlueskyAccount).not.toHaveBeenCalled();
    expect(console.error).toHaveBeenCalledWith("bluesky connect failed:", "createSession 401");
  });

  // Isolation test: malformed input is rejected before Bluesky is contacted.
  // Why: no network call for input that cannot be a handle or app password.
  it("validates the input before calling Bluesky", async () => {
    const res = await PUT(put({ identifier: "x", appPassword: "abcd-efgh-ijkl-mnop" }));
    expect(res.status).toBe(400);
    expect((await res.json()).error).toBe("Enter your Bluesky handle, e.g. you.bsky.social");
    expect(mocks.login).not.toHaveBeenCalled();
  });

  // Isolation test: DELETE removes the stored connection for the signed-in user only.
  // Why: disconnecting must not touch other users' connections.
  it("disconnects the signed-in user", async () => {
    expect(await (await DELETE()).json()).toEqual({ connected: false, handle: null });
    expect(mocks.deleteBlueskyAccount).toHaveBeenCalledWith("u1");
  });
});
