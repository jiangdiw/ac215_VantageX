/**
 * Bluesky posting rules, shared by the publish dialog (browser) and the publish API (server).
 * Length is counted in graphemes, which is what Bluesky counts. Links are marked as facets because Bluesky
 * does not turn plain URLs into links; facet positions are UTF-8 byte offsets.
 */

export const POST_MAX_GRAPHEMES = 300;
export const MAX_IMAGES = 4;
export const MAX_IMAGE_BYTES = 1_000_000;
/** Cloud Run rejects request bodies above 32 MB, so the video limit stays below that. */
export const MAX_VIDEO_BYTES = 30_000_000;
export const IMAGE_TYPES: readonly string[] = ["image/jpeg", "image/png", "image/webp"];
export const VIDEO_TYPES: readonly string[] = ["video/mp4"];
export const MEDIA_ACCEPT = [...IMAGE_TYPES, ...VIDEO_TYPES].join(",");

const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });
const encoder = new TextEncoder();

export function graphemeCount(text: string): number {
  return Array.from(segmenter.segment(text)).length;
}

export type MediaInfo = { type: string; size: number };

/** The first reason a post cannot be published, in plain language; null when it can. */
export function postProblem(text: string, media: MediaInfo[]): string | null {
  const body = text.trim();
  if (!body) return "Write something to post.";
  const length = graphemeCount(body);
  if (length > POST_MAX_GRAPHEMES) return `Bluesky posts are at most ${POST_MAX_GRAPHEMES} characters (this one has ${length}).`;
  const images = media.filter((m) => IMAGE_TYPES.includes(m.type));
  const videos = media.filter((m) => VIDEO_TYPES.includes(m.type));
  if (images.length + videos.length !== media.length) return "Attach JPEG, PNG or WebP images, or one MP4 video.";
  if (images.length > 0 && videos.length > 0) return "A post can have images or one video, not both.";
  if (videos.length > 1) return "A post can have one video.";
  if (images.length > MAX_IMAGES) return `A post can have up to ${MAX_IMAGES} images.`;
  if (images.some((m) => m.size > MAX_IMAGE_BYTES)) return "Each image must be 1 MB or smaller. Compress it and try again.";
  if (videos.some((m) => m.size > MAX_VIDEO_BYTES)) return "The video must be 30 MB or smaller.";
  return null;
}

export type LinkFacet = {
  index: { byteStart: number; byteEnd: number };
  features: Array<{ $type: "app.bsky.richtext.facet#link"; uri: string }>;
};

const URL_PATTERN = /https?:\/\/[^\s<>"']+/g;

/** Link facets for every http(s) URL in the text; trailing punctuation is left out of the link. */
export function linkFacets(text: string): LinkFacet[] {
  return Array.from(text.matchAll(URL_PATTERN), (m) => {
    const uri = m[0].replace(/[.,;:!?)\]]+$/, "");
    const byteStart = encoder.encode(text.slice(0, m.index ?? 0)).length;
    return {
      index: { byteStart, byteEnd: byteStart + encoder.encode(uri).length },
      features: [{ $type: "app.bsky.richtext.facet#link" as const, uri }],
    };
  });
}
