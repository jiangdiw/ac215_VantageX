import "server-only";

import { z } from "zod";

import bundled from "@/data/niche-formats.json";

/**
 * The overview's format card: median engagement vs the author's usual, per post format, over the peer snapshot
 * loaded on the VM. src/ingest/format_stats.py computes it; deploy/vm/load-snapshot.sh uploads it to GCS whenever a
 * snapshot is loaded, and the web app reads it at runtime, so a new snapshot needs no commit and no redeploy.
 * The copy in src/data/niche-formats.json is the fallback (local dev, or when GCS cannot be read).
 */
export const FormatStats = z.object({
  data_version: z.string(),
  computed_at: z.string(),
  posts_kept: z.number(),
  authors: z.number(),
  posts_labeled: z.number(),
  rows: z.array(z.object({ format: z.string(), posts: z.number(), median_ratio: z.number(), share_above: z.number() })),
});
export type FormatStats = z.infer<typeof FormatStats>;

export const BUNDLED_FORMAT_STATS: FormatStats = FormatStats.parse(bundled);

const TTL_MS = 60 * 60_000;
const RETRY_MS = 5 * 60_000;
const TIMEOUT_MS = 3_000;
const METADATA_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token";

let cached: { until: number; value: FormatStats } | null = null;

/** Test helper: forget the cached value. */
export function resetFormatStatsCache() {
  cached = null;
}

/** "gs://bucket/a/b.json" -> the Cloud Storage JSON API media URL; null for anything else. */
export function gcsMediaUrl(uri: string): string | null {
  const m = /^gs:\/\/([^/]+)\/(.+)$/.exec(uri);
  if (!m) return null;
  return `https://storage.googleapis.com/storage/v1/b/${m[1]}/o/${encodeURIComponent(m[2])}?alt=media`;
}

type Options = { uri?: string; fetchImpl?: typeof fetch; now?: () => number };

/**
 * The format stats for the overview card. With FORMAT_STATS_URI (gs://…) set, reads that object with the runtime
 * service account's token from the metadata server (Cloud Run, GKE) and caches it for an hour per server instance.
 * Without it, or on any failure (no metadata server, no access, bad JSON), returns the bundled copy, so the card
 * always renders.
 */
export async function getFormatStats(opts: Options = {}): Promise<FormatStats> {
  const uri = opts.uri ?? process.env.FORMAT_STATS_URI;
  const url = uri ? gcsMediaUrl(uri) : null;
  if (!url) return BUNDLED_FORMAT_STATS;
  const now = (opts.now ?? Date.now)();
  if (cached && now < cached.until) return cached.value;

  const fetchImpl = opts.fetchImpl ?? fetch;
  let value = BUNDLED_FORMAT_STATS;
  let ttl = RETRY_MS;
  try {
    const tokenRes = await fetchImpl(METADATA_TOKEN_URL, {
      headers: { "Metadata-Flavor": "Google" },
      signal: AbortSignal.timeout(TIMEOUT_MS),
      cache: "no-store",
    });
    if (!tokenRes.ok) throw new Error(`metadata token ${tokenRes.status}`);
    const { access_token } = (await tokenRes.json()) as { access_token: string };
    const res = await fetchImpl(url, {
      headers: { Authorization: `Bearer ${access_token}` },
      signal: AbortSignal.timeout(TIMEOUT_MS),
      cache: "no-store",
    });
    if (!res.ok) throw new Error(`GCS ${res.status}`);
    value = FormatStats.parse(await res.json());
    ttl = TTL_MS;
  } catch (err) {
    console.warn(`[format-stats] using the bundled copy: ${(err as Error).message}`);
  }
  // Cache the fallback too (for 5 minutes), so a missing object does not cost two requests per page view.
  cached = { until: now + ttl, value };
  return value;
}
