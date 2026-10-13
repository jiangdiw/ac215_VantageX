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
