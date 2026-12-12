import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ readSession: vi.fn(), listPublishedPosts: vi.fn() }));
vi.mock("@/lib/dal", () => ({ readSession: mocks.readSession }));
vi.mock("@/lib/bluesky-store", () => ({ listPublishedPosts: mocks.listPublishedPosts }));

const { GET } = await import("./route");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };

beforeEach(() => {
  vi.clearAllMocks();
  mocks.readSession.mockResolvedValue(USER);
});

describe("GET /api/bluesky/posts", () => {
  // Isolation test: the list needs a session.
  // Why: published posts are a user's own history.
  it("requires a session", async () => {
    mocks.readSession.mockResolvedValue(null);
    expect((await GET()).status).toBe(401);
    expect(mocks.listPublishedPosts).not.toHaveBeenCalled();
  });

  // Isolation test: each post is returned with its Bluesky address and creation time, and the AT URI is not exposed.
  // Why: the Published card links to the post on Bluesky; it needs the address, not internal identifiers.
  it("returns the posts with their Bluesky addresses", async () => {
    mocks.listPublishedPosts.mockResolvedValue([
      {
        id: "p1",
        handle: "chloeeyuu.bsky.social",
        text: "Hello",
        uri: "at://did:plc:abc/app.bsky.feed.post/3kx",
        createdAt: new Date("2026-12-08T00:00:00.000Z"),
      },
    ]);
    const body = await (await GET()).json();
    expect(mocks.listPublishedPosts).toHaveBeenCalledWith("u1");
    expect(body).toEqual({
      posts: [
        {
          id: "p1",
          text: "Hello",
          url: "https://bsky.app/profile/chloeeyuu.bsky.social/post/3kx",
          createdAt: "2026-12-08T00:00:00.000Z",
        },
      ],
    });
  });
});
