/**
 * Draft generation API contract, shared by the browser, the Next.js route handler and the
 * Python backend (POST {BACKEND_URL}/draft). The backend retrieves peer posts, asks Claude for
 * candidate posts grounded in them, and (from MS3) scores each candidate with the ranker.
 */
import { z } from "zod";

import { RetrievedPost } from "./retrieval-contract";

export const DraftRequest = z.object({
  idea: z.string().trim().min(10, "Describe the idea in at least a sentence").max(4000),
  /** Number of candidate posts to generate. */
  n: z.number().int().min(1).max(8).default(3),
  /** Number of similar peer posts to retrieve as grounding. */
  context_k: z.number().int().min(0).max(20).default(5),
  /** Ids of the user's own materials to cite (Source library, later milestone). */
  material_ids: z.array(z.string()).max(20).default([]),
});
export type DraftRequest = z.infer<typeof DraftRequest>;

export const Draft = z.object({
  id: z.string(),
  text: z.string(),
  /** Why this angle; shown next to the draft. */
  rationale: z.string(),
  /** Peer posts that informed the draft's format. */
  evidence_post_ids: z.array(z.string()),
  /** Chunks of the user's own publishable material the draft's facts rely on. */
  evidence_chunk_ids: z.array(z.string()).default([]),
  /** Ranker score (predicted engagement vs the author's usual, log scale); null until MS3. */
  score: z.number().nullable(),
});
export type Draft = z.infer<typeof Draft>;

export const MaterialChunk = z.object({
  chunk_id: z.string(),
  material_id: z.string(),
  title: z.string(),
  page: z.number().int(),
  text: z.string(),
  similarity: z.number(),
  permission: z.enum(["publishable", "internal"]),
});
export type MaterialChunk = z.infer<typeof MaterialChunk>;

export const DraftResponse = z.object({
  mode: z.enum(["live", "demo"]),
  /** Claude model id; null = mock generator (no API key on the backend). */
  model: z.string().nullable(),
  data_version: z.string(),
  drafts: z.array(Draft),
  evidence: z.object({ posts: z.array(RetrievedPost), chunks: z.array(MaterialChunk) }),
});
export type DraftResponse = z.infer<typeof DraftResponse>;
