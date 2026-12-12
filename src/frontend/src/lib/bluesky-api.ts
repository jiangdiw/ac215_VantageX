/**
 * The Bluesky (AT Protocol) calls publishing needs: log in with an app password, upload media, create a post.
 * Plain fetch, no SDK. Every call has a timeout. Errors carry a plain-language message for the browser;
 * the technical detail is for the server log only.
 */
import "server-only";

import { linkFacets } from "./bluesky-rules";

export const BLUESKY_PDS = "https://bsky.social";
const VIDEO_SERVICE = "https://video.bsky.app";
const VIDEO_SERVICE_DID = "did:web:video.bsky.app";
const VIDEO_DEADLINE_MS = 120_000;
const VIDEO_POLL_MS = 2_000;

export const REJECTED_LOGIN = "Bluesky did not accept that handle or app password.";
const RATE_LIMITED = "Bluesky is limiting requests right now. Try again in a few minutes.";
const UNREACHABLE = "Could not reach Bluesky. Please try again in a moment.";
const BAD_RESPONSE = "Bluesky returned an error. Please try again.";

export class BlueskyError extends Error {
  readonly status: number;
  readonly detail: string;

  constructor(status: number, message: string, detail: string = message) {
    super(message);
    this.name = "BlueskyError";
    this.status = status;
    this.detail = detail;
  }
}

export type FetchLike = (input: string | URL, init?: RequestInit) => Promise<Response>;
export type BlueskyOptions = {
  fetch?: FetchLike;
  pds?: string;
  timeoutMs?: number;
  sleep?: (ms: number) => Promise<void>;
};

export type Session = { did: string; handle: string; accessJwt: string; pds: string };
export type BlobRef = Record<string, unknown>;
export type PostEmbed =
  | { $type: "app.bsky.embed.images"; images: Array<{ image: BlobRef; alt: string }> }
  | { $type: "app.bsky.embed.video"; video: BlobRef };
export type CreatedPost = { uri: string; cid: string };

type Resolved = { fetch: FetchLike; pds: string; timeoutMs: number; sleep: (ms: number) => Promise<void> };

function resolve(opts?: BlueskyOptions): Resolved {
  return {
    fetch: opts?.fetch ?? ((input, init) => fetch(input, init)),
    pds: opts?.pds ?? BLUESKY_PDS,
    timeoutMs: opts?.timeoutMs ?? 20_000,
    sleep: opts?.sleep ?? ((ms) => new Promise((done) => setTimeout(done, ms))),
  };
}

async function send(o: Resolved, url: string, init: RequestInit): Promise<Response> {
  try {
    return await o.fetch(url, { ...init, signal: AbortSignal.timeout(o.timeoutMs), cache: "no-store" });
  } catch (err) {
    throw new BlueskyError(502, UNREACHABLE, `network: ${(err as Error).message}`);
  }
}

/** Reads a successful JSON answer; maps failed answers to plain messages. */
async function readJson<T>(res: Response, step: string, rejectedMessage?: string): Promise<T> {
  if (!res.ok) {
    if (res.status === 429) throw new BlueskyError(429, RATE_LIMITED, `${step} 429`);
    if (rejectedMessage && (res.status === 400 || res.status === 401)) {
      throw new BlueskyError(400, rejectedMessage, `${step} ${res.status}`);
    }
    if (res.status === 413) throw new BlueskyError(413, "Bluesky rejected a file as too large.", `${step} 413`);
    throw new BlueskyError(502, BAD_RESPONSE, `${step} ${res.status}`);
  }
  try {
    return (await res.json()) as T;
  } catch {
    throw new BlueskyError(502, BAD_RESPONSE, `${step}: body was not JSON`);
  }
}

/** Logs in with a handle and an app password (never the account password). */
export async function login(identifier: string, appPassword: string, opts?: BlueskyOptions): Promise<Session> {
  const o = resolve(opts);
  const res = await send(o, `${o.pds}/xrpc/com.atproto.server.createSession`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ identifier, password: appPassword }),
  });
  const body = await readJson<{ did?: string; handle?: string; accessJwt?: string }>(res, "createSession", REJECTED_LOGIN);
  if (!body.did || !body.handle || !body.accessJwt) throw new BlueskyError(502, BAD_RESPONSE, "createSession: missing fields");
  return { did: body.did, handle: body.handle, accessJwt: body.accessJwt, pds: o.pds };
}

export async function uploadBlob(session: Session, file: Blob, mime: string, opts?: BlueskyOptions): Promise<BlobRef> {
  const o = resolve(opts);
  const res = await send(o, `${session.pds}/xrpc/com.atproto.repo.uploadBlob`, {
    method: "POST",
    headers: { authorization: `Bearer ${session.accessJwt}`, "content-type": mime },
    body: file,
  });
  const body = await readJson<{ blob?: BlobRef }>(res, "uploadBlob");
  if (!body.blob) throw new BlueskyError(502, BAD_RESPONSE, "uploadBlob: no blob in answer");
  return body.blob;
}

type JobStatus = { jobId?: string; state?: string; blob?: BlobRef; error?: string };

/** Uploads a video through Bluesky's video service, then waits until the service has processed it. */
export async function uploadVideo(session: Session, file: Blob, name: string, opts?: BlueskyOptions): Promise<BlobRef> {
  const o = resolve(opts);
  const deadline = Date.now() + VIDEO_DEADLINE_MS;
  const exp = Math.floor(Date.now() / 1000) + 30 * 60;
  const auth = await send(
    o,
    `${session.pds}/xrpc/com.atproto.server.getServiceAuth?${new URLSearchParams({
      aud: VIDEO_SERVICE_DID,
      lxm: "app.bsky.video.uploadVideo",
      exp: String(exp),
    })}`,
    { headers: { authorization: `Bearer ${session.accessJwt}` } },
  );
  const { token } = await readJson<{ token?: string }>(auth, "getServiceAuth");
  if (!token) throw new BlueskyError(502, BAD_RESPONSE, "getServiceAuth: no token");

  const upload = await send(o, `${VIDEO_SERVICE}/xrpc/app.bsky.video.uploadVideo?${new URLSearchParams({ did: session.did, name })}`, {
    method: "POST",
    headers: { authorization: `Bearer ${token}`, "content-type": "video/mp4" },
    body: file,
  });
  let job = (await readJson<{ jobStatus?: JobStatus }>(upload, "uploadVideo")).jobStatus;
  while (job?.state !== "JOB_STATE_COMPLETED") {
    if (!job || job.state === "JOB_STATE_FAILED") {
      throw new BlueskyError(422, "Bluesky could not process that video. Try another file.", `video job failed: ${job?.error ?? "no job"}`);
    }
    if (!job.jobId || Date.now() > deadline) {
      throw new BlueskyError(504, "Video processing is taking too long. Try again later.", "video job timed out");
    }
    await o.sleep(VIDEO_POLL_MS);
    const poll = await send(o, `${VIDEO_SERVICE}/xrpc/app.bsky.video.getJobStatus?${new URLSearchParams({ jobId: job.jobId })}`, {});
    job = (await readJson<{ jobStatus?: JobStatus }>(poll, "getJobStatus")).jobStatus;
  }
  if (!job?.blob) throw new BlueskyError(502, BAD_RESPONSE, "video job completed without a blob");
  return job.blob;
}

/** Creates the post record (text, link facets and the media embed) in the user's repository. */
export async function createPost(session: Session, post: { text: string; embed?: PostEmbed }, opts?: BlueskyOptions): Promise<CreatedPost> {
  const o = resolve(opts);
  const facets = linkFacets(post.text);
  const record = {
    $type: "app.bsky.feed.post",
    text: post.text,
    ...(facets.length > 0 ? { facets } : {}),
    ...(post.embed ? { embed: post.embed } : {}),
    createdAt: new Date().toISOString(),
  };
  const res = await send(o, `${session.pds}/xrpc/com.atproto.repo.createRecord`, {
    method: "POST",
    headers: { authorization: `Bearer ${session.accessJwt}`, "content-type": "application/json" },
    body: JSON.stringify({ repo: session.did, collection: "app.bsky.feed.post", record }),
  });
  const body = await readJson<{ uri?: string; cid?: string }>(res, "createRecord");
  if (!body.uri || !body.cid) throw new BlueskyError(502, BAD_RESPONSE, "createRecord: missing uri or cid");
  return { uri: body.uri, cid: body.cid };
}

/** The public web address of a post, from its AT URI (at://did/app.bsky.feed.post/<rkey>). */
export function postUrl(handle: string, uri: string): string {
  return `https://bsky.app/profile/${handle}/post/${uri.split("/").pop() ?? ""}`;
}
