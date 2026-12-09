import { describe, expect, it, vi } from "vitest";

import { BlueskyError, createPost, login, postUrl, REJECTED_LOGIN, uploadBlob, uploadVideo } from "./bluesky-api";

type Call = { url: string; init: RequestInit };

/** A fake fetch that answers from a queue and records every call it receives. */
function fakeFetch(answers: Array<Response | Error>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: string | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init: init ?? {} });
    const next = answers.shift();
    if (!next) throw new Error("no answer queued");
    if (next instanceof Error) throw next;
    return next;
  });
  return { fn, calls };
}

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
const SESSION = { did: "did:plc:abc", handle: "ada.bsky.social", accessJwt: "jwt-1", pds: "https://bsky.social" };
const LOGIN_OK = json({ did: "did:plc:abc", handle: "ada.bsky.social", accessJwt: "jwt-1" });

describe("Bluesky API calls", () => {
  // Isolation test: login sends the handle and app password to createSession and returns the session.
  // Why: publishing needs a session for the user's own repository; the call must never use the account password.
  it("logs in with an app password", async () => {
    const f = fakeFetch([LOGIN_OK]);
    const session = await login("ada.bsky.social", "abcd-efgh-ijkl-mnop", { fetch: f.fn });
    expect(session).toEqual(SESSION);
    expect(f.calls[0].url).toBe("https://bsky.social/xrpc/com.atproto.server.createSession");
    expect(JSON.parse(String(f.calls[0].init.body))).toEqual({ identifier: "ada.bsky.social", password: "abcd-efgh-ijkl-mnop" });
  });

  // Isolation test: a refused login gives the plain "did not accept" message with status 400.
  // Why: the user needs to know to check the handle or app password, not to see a technical error.
  it("explains a refused login", async () => {
    const f = fakeFetch([json({ error: "AuthenticationRequired" }, 401)]);
    const err = await login("ada.bsky.social", "wrong", { fetch: f.fn }).catch((e: unknown) => e);
    expect(err).toBeInstanceOf(BlueskyError);
    expect((err as BlueskyError).status).toBe(400);
    expect((err as BlueskyError).message).toBe(REJECTED_LOGIN);
  });

  // Isolation test: rate limits and network failures give their own plain messages, with the detail kept for logs.
  // Why: users should know whether to wait or try again; the cause belongs in the server log.
  it("maps rate limits and network failures", async () => {
    const limited = fakeFetch([json({}, 429)]);
    const e1 = (await login("a.bsky.social", "p", { fetch: limited.fn }).catch((e: unknown) => e)) as BlueskyError;
    expect(e1.status).toBe(429);
    expect(e1.message).toBe("Bluesky is limiting requests right now. Try again in a few minutes.");

    const down = fakeFetch([new Error("ECONNRESET")]);
    const e2 = (await login("a.bsky.social", "p", { fetch: down.fn }).catch((e: unknown) => e)) as BlueskyError;
    expect(e2.status).toBe(502);
    expect(e2.message).toBe("Could not reach Bluesky. Please try again in a moment.");
    expect(e2.detail).toContain("ECONNRESET");
  });

  // Isolation test: uploadBlob sends the raw bytes with the session token and the file's type, and returns the blob.
  // Why: images must be stored on the user's repository before a post can refer to them.
  it("uploads a blob with the session token and MIME type", async () => {
    const blob = { $type: "blob", ref: { $link: "bafkrei" }, mimeType: "image/png", size: 3 };
    const f = fakeFetch([json({ blob })]);
    const file = new Blob([new Uint8Array([1, 2, 3])], { type: "image/png" });
    expect(await uploadBlob(SESSION, file, "image/png", { fetch: f.fn })).toEqual(blob);
    expect(f.calls[0].url).toBe("https://bsky.social/xrpc/com.atproto.repo.uploadBlob");
    expect(f.calls[0].init.headers).toEqual({ authorization: "Bearer jwt-1", "content-type": "image/png" });
  });

  // Isolation test: uploadVideo gets a service token, uploads to the video service, then polls until the job completes.
  // Why: Bluesky processes videos asynchronously; the post can only refer to the video once processing is done.
  it("uploads a video and waits for processing", async () => {
    const blob = { $type: "blob", ref: { $link: "bafyvid" }, mimeType: "video/mp4", size: 9 };
    const f = fakeFetch([
      json({ token: "svc-token" }),
      json({ jobStatus: { jobId: "job-1", state: "JOB_STATE_CREATED" } }),
      json({ jobStatus: { jobId: "job-1", state: "JOB_STATE_COMPLETED", blob } }),
    ]);
    const sleep = vi.fn(async () => undefined);
    const file = new Blob([new Uint8Array(9)], { type: "video/mp4" });
    expect(await uploadVideo(SESSION, file, "clip.mp4", { fetch: f.fn, sleep })).toEqual(blob);
    expect(f.calls[0].url).toContain("com.atproto.server.getServiceAuth");
    expect(f.calls[0].url).toContain("aud=did%3Aweb%3Avideo.bsky.app");
    expect(f.calls[1].init.headers).toEqual({ authorization: "Bearer svc-token", "content-type": "video/mp4" });
    expect(f.calls[2].url).toContain("jobId=job-1");
    expect(sleep).toHaveBeenCalledTimes(1);
  });

  // Isolation test: a video the service fails to process gives a plain message with status 422.
  // Why: the user should be asked for another file, not shown a job id.
  it("reports a video that cannot be processed", async () => {
    const f = fakeFetch([
      json({ token: "svc-token" }),
      json({ jobStatus: { jobId: "job-2", state: "JOB_STATE_FAILED", error: "codec" } }),
    ]);
    const err = (await uploadVideo(SESSION, new Blob([]), "x.mp4", { fetch: f.fn }).catch((e: unknown) => e)) as BlueskyError;
    expect(err.status).toBe(422);
    expect(err.message).toBe("Bluesky could not process that video. Try another file.");
  });

  // Isolation test: createPost writes the text, link facets and embed into an app.bsky.feed.post record and returns its URI.
  // Why: the record is what Bluesky shows; the facets make links clickable and the embed attaches media.
  it("creates the post record with facets and embed", async () => {
    const f = fakeFetch([json({ uri: "at://did:plc:abc/app.bsky.feed.post/3kx", cid: "bafycid" })]);
    const embed = { $type: "app.bsky.embed.images" as const, images: [{ image: { ref: "x" }, alt: "" }] };
    const created = await createPost(SESSION, { text: "See https://example.com", embed }, { fetch: f.fn });
    expect(created).toEqual({ uri: "at://did:plc:abc/app.bsky.feed.post/3kx", cid: "bafycid" });
    const body = JSON.parse(String(f.calls[0].init.body));
    expect(body.repo).toBe("did:plc:abc");
    expect(body.collection).toBe("app.bsky.feed.post");
    expect(body.record).toMatchObject({ $type: "app.bsky.feed.post", text: "See https://example.com", embed });
    expect(body.record.facets[0].features[0].uri).toBe("https://example.com");
  });

  // Unit test: postUrl builds the public web address of a post from its AT URI.
  // Why: the user needs a link they can open to see the published post.
  it("builds the public post address", () => {
    expect(postUrl("ada.bsky.social", "at://did:plc:abc/app.bsky.feed.post/3kx")).toBe(
      "https://bsky.app/profile/ada.bsky.social/post/3kx",
    );
  });
});
