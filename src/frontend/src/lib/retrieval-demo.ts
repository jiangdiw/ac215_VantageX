/**
 * Demo retrieval over the bundled synthetic sample (no backend, no API keys).
 * Lexical cosine similarity stands in for embeddings, so results are only indicative.
 */
import demo from "@/demo/peer-posts.json";

import type { RetrieveRequest, RetrieveResponse, RetrievedPost } from "./retrieval-contract";

type DemoPost = Omit<RetrievedPost, "similarity" | "url" | "media" | "quoted">;

const STOPWORDS = new Set(
  "the and for with that this from what how are was were you your our their have has had not but its into about over more most".split(" "),
);

export function tokens(text: string): Set<string> {
  return new Set(
    text
      .toLowerCase()
      .split(/[^a-z0-9]+/)
      .filter((t) => t.length > 2 && !STOPWORDS.has(t)),
  );
}

export function cosine(a: Set<string>, b: Set<string>): number {
  if (!a.size || !b.size) return 0;
  let shared = 0;
  for (const t of a) if (b.has(t)) shared++;
  return shared / Math.sqrt(a.size * b.size);
}

/** Similarity-weighted mean y over the top-n labeled neighbours with positive similarity. */
export function knnFeature(scored: Array<{ similarity: number; y: number | null }>, n = 20) {
  const usable = scored.filter((p) => p.y !== null && p.similarity > 0).slice(0, n);
  const weight = usable.reduce((s, p) => s + p.similarity, 0);
  if (!usable.length || weight === 0) return { value: null, n_used: usable.length };
  return { value: usable.reduce((s, p) => s + p.similarity * (p.y as number), 0) / weight, n_used: usable.length };
}

export function demoRetrieve(req: RetrieveRequest, posts: DemoPost[] = demo.posts as DemoPost[]): RetrieveResponse {
  const q = tokens(req.query);
  const scored = posts
    .map((p) => ({
      ...p,
      similarity: Number(cosine(q, tokens(p.text)).toFixed(4)),
      url: null,
      media: [],
      quoted: null,
    }))
    .sort((a, b) => b.similarity - a.similarity || a.post_id.localeCompare(b.post_id));
  return {
    mode: "demo",
    query: req.query,
    k: req.k,
    data_version: demo.data_version,
    results: scored.slice(0, req.k),
    knn: knnFeature(scored),
  };
}
