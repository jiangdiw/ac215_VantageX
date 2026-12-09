import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ getBlueskyCredentials: vi.fn(), recordPublishedPost: vi.fn() }));
vi.mock("@/lib/bluesky-store", () => ({
  getBlueskyCredentials: mocks.getBlueskyCredentials,
  recordPublishedPost: mocks.recordPublishedPost,
}));

const { PublishError, publishPost } = await import("./publish");

const CREDS = { handle: "ada.bsky.social", did: "did:plc:abc", appPassword: "abcd-efgh-ijkl-mnop" };
const LOGIN_OK = { did: "did:plc:abc", handle: "ada.bsky.social", accessJwt: "jwt-1" };
const POSTED = { uri: "at://did:plc:abc/app.bsky.feed.post/3kx", cid: "bafycid" };

/** A fake fetch answering from a queue; records every call. */
function fakeFetch(answers: Response[]) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fn = vi.fn(async (input: string | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init: init ?? {} });
    const next = answers.shift();
    if (!next) throw new Error("no answer queued");
    return next;
  });
  return { fn, calls };
}
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getBlueskyCredentials.mockResolvedValue(CREDS);
  mocks.recordPublishedPost.mockResolvedValue(undefined);
});

describe("publishPost", () => {
  // Isolation test: empty or too-long text is refused before any Bluesky call or stored credential is read.
  // Why: invalid posts should cost nothing and never reach Bluesky.
  it("refuses invalid text before contacting Bluesky", async () => {
    const f = fakeFetch([]);
    const err = await publishPost("u1", { text: "   ", media: [] }, { fetch: f.fn }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(PublishError);
    expect((err as InstanceType<typeof PublishError>).status).toBe(400);
    expect(f.fn).not.toHaveBeenCalled();
    expect(mocks.getBlueskyCredentials).not.toHaveBeenCalled();
  });

  // Isolation test: a user without a connected account is asked to connect first, with no Bluesky call.
  // Why: publishing must only ever use the user's own account.
  it("asks the user to connect first", async () => {
    mocks.getBlueskyCredentials.mockResolvedValue(null);
    const f = fakeFetch([]);
    const err = (await publishPost("u1", { text: "Hello there", media: [] }, { fetch: f.fn }).catch((e: unknown) => e)) as InstanceType<typeof PublishError>;
    expect(err.status).toBe(409);
    expect(err.message).toBe("Connect your Bluesky account on the Account page first.");
    expect(f.fn).not.toHaveBeenCalled();
  });

  // Isolation test: a text post logs in with the stored app password, creates the record, stores the history row and returns its address.
  // Why: this is the whole happy path; the stored row lets the team see what was published and when.
  it("publishes the text and records the post", async () => {
    const f = fakeFetch([json(LOGIN_OK), json(POSTED)]);
    const result = await publishPost("u1", { text: "  Hello there  ", media: [] }, { fetch: f.fn, sleep: async () => undefined });
    expect(result).toEqual({ ...POSTED, url: "https://bsky.app/profile/ada.bsky.social/post/3kx", handle: "ada.bsky.social" });
    expect(JSON.parse(String(f.calls[0].init.body))).toEqual({ identifier: "ada.bsky.social", password: CREDS.appPassword });
    expect(JSON.parse(String(f.calls[1].init.body)).record.text).toBe("Hello there");
    expect(mocks.recordPublishedPost).toHaveBeenCalledWith({
      userId: "u1",
      handle: "ada.bsky.social",
      text: "Hello there",
      uri: POSTED.uri,
      cid: POSTED.cid,
      mediaCount: 0,
    });
  });

  // Isolation test: attached images are uploaded first and the post embeds them in order.
  // Why: the embed must refer to uploaded blobs, and the media count must be recorded.
  it("uploads attached images before creating the post", async () => {
    const blob = { $type: "blob", ref: { $link: "b" }, mimeType: "image/png", size: 4 };
    const f = fakeFetch([json(LOGIN_OK), json({ blob }), json({ blob }), json(POSTED)]);
    const media = [
      new File([new Uint8Array(4)], "a.png", { type: "image/png" }),
      new File([new Uint8Array(4)], "b.png", { type: "image/png" }),
    ];
    await publishPost("u1", { text: "Two pictures", media }, { fetch: f.fn });
    const record = JSON.parse(String(f.calls[3].init.body)).record;
    expect(record.embed.$type).toBe("app.bsky.embed.images");
    expect(record.embed.images).toHaveLength(2);
    expect(mocks.recordPublishedPost.mock.calls[0][0].mediaCount).toBe(2);
  });

  // Isolation test: a saved password that Bluesky refuses asks the user to reconnect, and nothing is posted.
  // Why: a revoked app password is a common cause; the message should say what to do.
  it("asks the user to reconnect when the saved password is refused", async () => {
    const f = fakeFetch([json({ error: "AuthenticationRequired" }, 401)]);
    const err = (await publishPost("u1", { text: "Hello there", media: [] }, { fetch: f.fn }).catch((e: unknown) => e)) as InstanceType<typeof PublishError>;
    expect(err.status).toBe(409);
    expect(err.message).toBe("Bluesky rejected your saved app password. Reconnect your account on the Account page.");
    expect(mocks.recordPublishedPost).not.toHaveBeenCalled();
  });

  // Isolation test: when the post is live but the history row cannot be written, the user still gets success.
  // Why: telling the user a live post failed would invite a duplicate post.
  it("does not report a failed history write as a failed post", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    mocks.recordPublishedPost.mockRejectedValue(new Error("db down"));
    const f = fakeFetch([json(LOGIN_OK), json(POSTED)]);
    const result = await publishPost("u1", { text: "Hello there", media: [] }, { fetch: f.fn });
    expect(result.uri).toBe(POSTED.uri);
    expect(console.error).toHaveBeenCalledWith("published post not recorded:", "db down");
  });
});
