import "server-only";

import { z } from "zod";

import demo from "@/data/niche-formats.json";

/**
 * The overview's format card: median engagement vs the author's usual, per post format, over the peer snapshot the
 * ML API has loaded. deploy/vm/peer-stats.sh publishes one file per snapshot to gs://…/peers/<snapshot>/, and the
 * ML API serves the one matching its index at GET /stats/formats. The web app needs no bucket access and no
 * redeploy when the snapshot changes. src/data/niche-formats.json is demo data for runs without BACKEND_URL.
 */
export const FormatStatsData = z.object({
  data_version: z.string(),
  computed_at: z.string(),
  posts_kept: z.number(),
  authors: z.number(),
  posts_labeled: z.number(),
  rows: z.array(z.object({ format: z.string(), posts: z.number(), median_ratio: z.number(), share_above: z.number() })),
});
export type FormatStats = z.infer<typeof FormatStatsData> & { mode: "live" | "demo" };

export const DEMO_FORMAT_STATS: FormatStats = { ...FormatStatsData.parse(demo), mode: "demo" };

const TTL_MS = 60 * 60_000;
const RETRY_MS = 5 * 60_000;
const TIMEOUT_MS = 5_000;

let cached: { until: number; value: FormatStats | null } | null = null;

/** Test helper: forget the cached value. */
export function resetFormatStatsCache() {
  cached = null;
}

type Options = { backend?: string; fetchImpl?: typeof fetch; now?: () => number };

/**
 * The format stats from {BACKEND_URL}/stats/formats, cached for an hour per server instance. Without BACKEND_URL the
 * demo stats are returned. Returns null when the ML API is down or has no stats for its snapshot (the card then says
 * so); a failure is remembered for 5 minutes, so a stopped VM does not slow every page view.
 */
export async function getFormatStats(opts: Options = {}): Promise<FormatStats | null> {
  const backend = opts.backend ?? process.env.BACKEND_URL;
  if (!backend) return DEMO_FORMAT_STATS;
  const now = (opts.now ?? Date.now)();
  if (cached && now < cached.until) return cached.value;

  let value: FormatStats | null = null;
  try {
    const res = await (opts.fetchImpl ?? fetch)(new URL("/stats/formats", backend), {
      signal: AbortSignal.timeout(TIMEOUT_MS),
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`ML API returned ${res.status}`);
    value = { ...FormatStatsData.parse(await res.json()), mode: "live" };
  } catch (err) {
    console.warn(`[format-stats] unavailable: ${(err as Error).message}`);
  }
  cached = { until: now + (value ? TTL_MS : RETRY_MS), value };
  return value;
}
