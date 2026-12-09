import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), publishPost: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/publish", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/publish")>()),
  publishPost: mocks.publishPost,
}));
vi.mock("@/lib/bluesky-store", () => ({
  getBlueskyCredentials: vi.fn(),
  recordPublishedPost: vi.fn(),
}));

const { POST } = await import("./route");
const { PublishError } = await import("@/lib/publish");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };
const RESULT = { uri: "at://did:plc:abc/app.bsky.feed.post/3kx", cid: "c", url: "https://bsky.app/profile/ada.bsky.social/post/3kx", handle: "ada.bsky.social" };

function publish(fields: Record<string, string>, files: File[] = [], contentLength?: number): NextRequest {
  const form = new FormData();
  for (const [k, v] of Object.entries(fields)) form.set(k, v);
  for (const f of files) form.append("media", f);
  const headers = contentLength === undefined ? undefined : { "content-length": String(contentLength) };
  return new NextRequest("http://localhost/api/bluesky/publish", { method: "POST", body: form, headers });
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});

describe("POST /api/bluesky/publish", () => {
  // Isolation test: publishing answers 401 without a session and 403 from the demo workspace; nothing is posted.
  // Why: a post is public and goes out from a real account; only the owner may trigger it.
  it("requires a session and refuses the demo workspace", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await POST(publish({ text: "Hello there", confirm: "yes" }))).status).toBe(401);
    mocks.readSession.mockResolvedValue({ ...USER, isDemo: true });
    expect((await POST(publish({ text: "Hello there", confirm: "yes" }))).status).toBe(403);
    expect(mocks.publishPost).not.toHaveBeenCalled();
  });

  // Isolation test: a request without the explicit confirm field is refused and not published.
  // Why: the server must not rely on the browser alone to ask the user before a public post.
  it("refuses to publish without an explicit confirmation", async () => {
    const res = await POST(publish({ text: "Hello there" }));
    expect(res.status).toBe(400);
    expect((await res.json()).error).toBe("Confirm before publishing. The post goes out publicly.");
    expect(mocks.publishPost).not.toHaveBeenCalled();
  });

  // Isolation test: a confirmed request passes the text and attached files to publishPost for the signed-in user.
  // Why: the post must be made for the session user, with exactly the text and media they confirmed.
  it("publishes the confirmed text and media for the signed-in user", async () => {
    mocks.publishPost.mockResolvedValue(RESULT);
    const file = new File([new Uint8Array(4)], "a.png", { type: "image/png" });
    const res = await POST(publish({ text: "Hello there", confirm: "yes" }, [file]));
    expect(await res.json()).toEqual(RESULT);
    const [userId, input] = mocks.publishPost.mock.calls[0];
    expect(userId).toBe("u1");
    expect(input.text).toBe("Hello there");
    expect(input.media).toHaveLength(1);
    expect(input.media[0].name).toBe("a.png");
  });

  // Isolation test: plain-language publish errors reach the browser with their status.
  // Why: the user should see what to do next (for example connect the account), not an internal error.
  it("shows publish errors in plain language", async () => {
    mocks.publishPost.mockRejectedValue(new PublishError(409, "Connect your Bluesky account on the Account page first."));
    const res = await POST(publish({ text: "Hello there", confirm: "yes" }));
    expect(res.status).toBe(409);
    expect(await res.json()).toEqual({ error: "Connect your Bluesky account on the Account page first." });
  });

  // Isolation test: an oversized request is refused before its body is read.
  // Why: the platform limit is 32 MB; a bigger upload should fail fast with a clear message.
  it("refuses oversized requests before reading them", async () => {
    const res = await POST(publish({ text: "Hello there", confirm: "yes" }, [], 40_000_000));
    expect(res.status).toBe(413);
    expect(mocks.publishPost).not.toHaveBeenCalled();
  });
});
