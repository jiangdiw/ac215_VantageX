/**
 * Draft generation API contract, shared by the browser, the Next.js route handler and the
 * Python backend (POST {BACKEND_URL}/draft). The backend retrieves peer posts, asks Claude for
 * candidate posts grounded in them, and (from MS3) scores each candidate with the ranker.
 */
import { z } from "zod";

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
  /** Peer posts the draft was grounded on. */
  evidence_post_ids: z.array(z.string()),
  /** Ranker score (predicted engagement vs the author's usual, log scale); null until MS3. */
  score: z.number().nullable(),
});
export type Draft = z.infer<typeof Draft>;

export const DraftResponse = z.object({
  mode: z.enum(["live", "demo"]),
  model: z.string().nullable(),
  data_version: z.string(),
  drafts: z.array(Draft),
});
export type DraftResponse = z.infer<typeof DraftResponse>;
