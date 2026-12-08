import { beforeEach, describe, expect, it, vi } from "vitest";

import { DEMO_FORMAT_STATS, getFormatStats, resetFormatStatsCache } from "./format-stats";

const BACKEND = "http://ml.test:8080";

/** Synthetic stats for a made-up snapshot (aggregates only, no post text). */
const fresh = {
  data_version: "20261206-synthetic",
  computed_at: "2026-12-06",
  posts_kept: 10,
  authors: 3,
  posts_labeled: 9,
  rows: [{ format: "Image", posts: 4, median_ratio: 1.2, share_above: 0.75 }],
};

/** A fetch that answers every request with `body` and `status`. */
const fakeFetch = (body: unknown, status = 200) =>
  vi.fn(async () => new Response(JSON.stringify(body), { status })) as unknown as typeof fetch;

// getFormatStats(): the overview format card's data, served by the ML API for the snapshot its index holds.
describe("getFormatStats", () => {
  beforeEach(() => resetFormatStatsCache());

  // Unit test: without a backend the bundled demo stats are returned, marked "demo", and nothing is fetched.
  // Why: local dev and demo deploys have no ML API; the card must still render and say it shows demo data.
  it("returns demo stats without BACKEND_URL", async () => {
    const fetchImpl = vi.fn() as unknown as typeof fetch;
    const got = await getFormatStats({ backend: "", fetchImpl });
    expect(got).toBe(DEMO_FORMAT_STATS);
    expect(got?.mode).toBe("demo");
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  // Isolation test: the live stats come from {BACKEND_URL}/stats/formats, marked "live", and are cached.
  // Why: a new snapshot reaches the card through the ML API, with no redeploy and no bucket access for the web app.
  it("reads /stats/formats from the ML API and caches it for an hour", async () => {
    const fetchImpl = fakeFetch(fresh);
    const got = await getFormatStats({ backend: BACKEND, fetchImpl, now: () => 0 });
    expect(got).toMatchObject({ data_version: "20261206-synthetic", mode: "live" });
    expect(String((fetchImpl as unknown as ReturnType<typeof vi.fn>).mock.calls[0][0])).toBe(`${BACKEND}/stats/formats`);
    await getFormatStats({ backend: BACKEND, fetchImpl, now: () => 30 * 60_000 });
    expect(fetchImpl).toHaveBeenCalledTimes(1);
  });

  // Isolation test: a 404 (stats not published) and a malformed body both give null instead of an error.
  // Why: the card then says the stats are unavailable; it must never show stale or demo numbers as live.
  it("returns null when the ML API fails or answers something unexpected", async () => {
    expect(await getFormatStats({ backend: BACKEND, fetchImpl: fakeFetch({}, 404), now: () => 0 })).toBeNull();
    resetFormatStatsCache();
    expect(await getFormatStats({ backend: BACKEND, fetchImpl: fakeFetch({ rows: 1 }), now: () => 0 })).toBeNull();
  });

  // Unit test: a failure is cached briefly, then the ML API is asked again.
  // Why: a stopped VM should not slow every page view, but the card should recover soon after it starts.
  it("asks again 5 minutes after a failure", async () => {
    await getFormatStats({ backend: BACKEND, fetchImpl: fakeFetch({}, 503), now: () => 0 });
    const got = await getFormatStats({ backend: BACKEND, fetchImpl: fakeFetch(fresh), now: () => 6 * 60_000 });
    expect(got?.mode).toBe("live");
  });
});
