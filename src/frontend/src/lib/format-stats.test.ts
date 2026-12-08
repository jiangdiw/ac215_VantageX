import { beforeEach, describe, expect, it, vi } from "vitest";

import { BUNDLED_FORMAT_STATS, gcsMediaUrl, getFormatStats, resetFormatStatsCache } from "./format-stats";

const URI = "gs://bucket/stats/formats/latest.json";

/** Synthetic stats for a made-up snapshot (aggregates only, no post text). */
const fresh = {
  data_version: "20261206-synthetic",
  computed_at: "2026-12-06",
  note: "synthetic",
  posts_input: 12,
  posts_kept: 10,
  authors: 3,
  posts_labeled: 9,
  rows: [{ format: "Image", posts: 4, median_ratio: 1.2, share_above: 0.75 }],
};

/** A fetch that answers the metadata token request and then the GCS object request with `body` / `status`. */
function fakeFetch(body: unknown, status = 200) {
  return vi.fn(async (url: string | URL) =>
    String(url).includes("metadata.google.internal")
      ? new Response(JSON.stringify({ access_token: "t" }))
      : new Response(JSON.stringify(body), { status }),
  ) as unknown as typeof fetch;
}

// getFormatStats(): the overview format card's data, read from GCS at runtime with the bundled copy as fallback.
describe("getFormatStats", () => {
  beforeEach(() => resetFormatStatsCache());

  it("returns the bundled copy when no URI is configured", async () => {
    // Unit test: without FORMAT_STATS_URI the bundled niche-formats.json is used and nothing is fetched.
    // Why: local dev and tests have no GCS access; the card must still render.
    const fetchImpl = vi.fn() as unknown as typeof fetch;
    expect(await getFormatStats({ uri: "", fetchImpl })).toBe(BUNDLED_FORMAT_STATS);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  it("reads the object from GCS with the metadata token and caches it", async () => {
    // Isolation test: a fresh object in GCS replaces the bundled copy, sent with the bearer token, and is cached.
    // Why: this is the automatic update path; a new snapshot must reach the card without a redeploy.
    const fetchImpl = fakeFetch(fresh);
    const got = await getFormatStats({ uri: URI, fetchImpl, now: () => 0 });
    expect(got.data_version).toBe("20261206-synthetic");
    const [, gcsCall] = (fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls;
    expect(String(gcsCall[0])).toBe(gcsMediaUrl(URI));
    expect(gcsCall[1].headers.Authorization).toBe("Bearer t");
    await getFormatStats({ uri: URI, fetchImpl, now: () => 30 * 60_000 });
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("falls back to the bundled copy on a GCS error or a malformed object", async () => {
    // Isolation test: a 403 and an object missing its rows both give the bundled copy instead of an error.
    // Why: a missing permission or a bad upload must not break the overview page.
    expect(await getFormatStats({ uri: URI, fetchImpl: fakeFetch({}, 403), now: () => 0 })).toBe(BUNDLED_FORMAT_STATS);
    resetFormatStatsCache();
    expect(await getFormatStats({ uri: URI, fetchImpl: fakeFetch({ data_version: "x" }), now: () => 0 })).toBe(
      BUNDLED_FORMAT_STATS,
    );
  });

  it("retries a failed read after 5 minutes, not an hour", async () => {
    // Unit test: after a failure the fallback is cached briefly, then GCS is asked again.
    // Why: the object may be uploaded right after the web app starts; the card should pick it up soon.
    await getFormatStats({ uri: URI, fetchImpl: fakeFetch({}, 404), now: () => 0 });
    const got = await getFormatStats({ uri: URI, fetchImpl: fakeFetch(fresh), now: () => 6 * 60_000 });
    expect(got.data_version).toBe("20261206-synthetic");
  });
});

// gcsMediaUrl(): turns a gs:// URI into the Cloud Storage JSON API download URL.
describe("gcsMediaUrl", () => {
  it("encodes the object path and rejects other schemes", () => {
    // Unit test: slashes in the object name are percent-encoded; http(s) URIs give null.
    // Why: the JSON API needs the object name as one encoded path segment.
    expect(gcsMediaUrl("gs://b/stats/formats/latest.json")).toBe(
      "https://storage.googleapis.com/storage/v1/b/b/o/stats%2Fformats%2Flatest.json?alt=media",
    );
    expect(gcsMediaUrl("https://example.com/x.json")).toBeNull();
  });
});
