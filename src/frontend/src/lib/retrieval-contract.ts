/**
 * Retrieval API contract shared by the browser, the Next.js route handler and the
 * Python backend (POST {BACKEND_URL}/retrieve). Documented in docs/ui_spec.md.
 */
import { z } from "zod";

export const RetrieveRequest = z.object({
  query: z.string().trim().min(3, "Describe your idea in a few words").max(2000),
  k: z.number().int().min(1).max(20).default(5),
});
export type RetrieveRequest = z.infer<typeof RetrieveRequest>;

export const PostMedia = z.object({
  type: z.enum(["photo", "video", "gif"]),
  /** Image to show: the photo itself, or the video / GIF preview. Playback stays on X. */
  url: z.string(),
  width: z.number().int().nullable().default(null),
  height: z.number().int().nullable().default(null),
  duration_ms: z.number().int().nullable().default(null),
});
export type PostMedia = z.infer<typeof PostMedia>;

export const QuotedPost = z.object({
  post_id: z.string(),
  author: z.string().nullable(),
  author_name: z.string().nullable().default(null),
  created_at: z.string().nullable().default(null),
  text: z.string(),
  url: z.string().nullable().default(null),
  media: z.array(PostMedia).default([]),
});
export type QuotedPost = z.infer<typeof QuotedPost>;

export const RetrievedPost = z.object({
  post_id: z.string(),
  author: z.string(),
  author_followers: z.number().int().nullable(),
  created_at: z.string(),
  text: z.string(),
  similarity: z.number(),
  /** Engagement relative to the author's usual (log scale); null when the post has no label. */
  y: z.number().nullable(),
  likes: z.number().int(),
  reposts: z.number().int(),
  replies: z.number().int(),
  quotes: z.number().int(),
  url: z.string().nullable(),
  /** The post's own photos / videos (from the canonical snapshot); empty for older backends. */
  media: z.array(PostMedia).default([]),
  /** The post it quotes, if any. */
  quoted: QuotedPost.nullable().default(null),
});
export type RetrievedPost = z.infer<typeof RetrievedPost>;

export const RetrieveResponse = z.object({
  mode: z.enum(["live", "demo"]),
  query: z.string(),
  k: z.number().int(),
  data_version: z.string(),
  results: z.array(RetrievedPost),
  knn: z.object({
    /** Similarity-weighted mean y of the most similar labeled posts. */
    value: z.number().nullable(),
    n_used: z.number().int(),
  }),
});
export type RetrieveResponse = z.infer<typeof RetrieveResponse>;
