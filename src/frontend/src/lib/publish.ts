/**
 * Publishes a post to the user's own Bluesky account: log in with their app password, upload any media,
 * create the post, and record it. Callers must have checked the user's session and the explicit confirmation.
 */
import "server-only";

import {
  BlueskyError,
  createPost,
  login,
  postUrl,
  uploadBlob,
  uploadVideo,
  type BlobRef,
  type BlueskyOptions,
  type PostEmbed,
  type Session,
} from "./bluesky-api";
import { postProblem, VIDEO_TYPES } from "./bluesky-rules";
import { getBlueskyCredentials, recordPublishedPost } from "./bluesky-store";

/** A failure the browser should see as-is (status and message are plain language). */
export class PublishError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "PublishError";
    this.status = status;
  }
}

export type PublishResult = { uri: string; cid: string; url: string; handle: string };

export async function publishPost(
  userId: string,
  input: { text: string; media: File[] },
  opts?: BlueskyOptions,
): Promise<PublishResult> {
  const text = input.text.trim();
  const problem = postProblem(text, input.media);
  if (problem) throw new PublishError(400, problem);

  const creds = await getBlueskyCredentials(userId);
  if (!creds) throw new PublishError(409, "Connect your Bluesky account on the Account page first.");

  try {
    let session: Session;
    try {
      session = await login(creds.handle, creds.appPassword, opts);
    } catch (err) {
      if (err instanceof BlueskyError && err.status === 400) {
        throw new PublishError(409, "Bluesky rejected your saved app password. Reconnect your account on the Account page.");
      }
      throw err;
    }
    const embed = await uploadMedia(session, input.media, opts);
    const { uri, cid } = await createPost(session, { text, embed }, opts);
    try {
      await recordPublishedPost({ userId, handle: session.handle, text, uri, cid, mediaCount: input.media.length });
    } catch (err) {
      // The post is live; a failed history write must not tell the user it failed.
      console.error("published post not recorded:", (err as Error).message);
    }
    return { uri, cid, url: postUrl(session.handle, uri), handle: session.handle };
  } catch (err) {
    if (err instanceof BlueskyError) {
      console.error("bluesky publish failed:", err.detail);
      throw new PublishError(err.status, err.message);
    }
    throw err;
  }
}

async function uploadMedia(
  session: Session,
  media: File[],
  opts?: BlueskyOptions,
): Promise<PostEmbed | undefined> {
  if (media.length === 0) return undefined;
  const [first] = media;
  if (VIDEO_TYPES.includes(first.type)) {
    return { $type: "app.bsky.embed.video", video: await uploadVideo(session, first, first.name || "video.mp4", opts) };
  }
  const images: Array<{ image: BlobRef; alt: string }> = [];
  for (const file of media) {
    images.push({ image: await uploadBlob(session, file, file.type, opts), alt: "" });
  }
  return { $type: "app.bsky.embed.images", images };
}
