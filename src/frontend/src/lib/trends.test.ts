import { beforeEach, describe, expect, it, vi } from "vitest";

import { DEMO_TRENDS } from "./trends-demo";
import { TrendApiResponse, TrendSuggestions } from "./trends-contract";
import { GENERIC_NAMES, getTrendSuggestions, pickSuggestions, resetTrendCache, TrendsError } from "./trends";

const item = (name: string, score: number, extra: Record<string, unknown> = {}) => ({
  rank: 1,
  name,
  display: name.toUpperCase(),
  source: "arxiv",
  detected_week: "2026-11-02",
  weeks_ago: 1,
  lasting_score: score,
  burst_z: 2,
  n_sources_last_4_weeks: 2,
  sources_last_4_weeks: ["arxiv", "github"],
  reasons: [
    { feature: "a", label: "many Bluesky posts", effect: "lowers", contribution: -0.2 },
    { feature: "b", label: "spread here from another platform", effect: "raises", contribution: 0.4 },
  ],
  ...extra,
});

const api = (names: Array<[string, number]>) => ({
  as_of_week: "2026-11-09",
  view: "lasting",
  total: names.length,
  items: names.map(([n, s]) => item(n, s)),
});

// The typed parameter lets tests read the requested URL from mock.calls.
const okFetch = (body: unknown) =>
  vi.fn(async (input: RequestInfo | URL) => {
    void input;
    return new Response(JSON.stringify(body), { status: 200 });
  });

beforeEach(() => resetTrendCache());

// pickSuggestions(): picks the trend names shown as suggestions from the trend model's ranked list. Unit tests.
describe("pickSuggestions", () => {
  const parse = (names: Array<[string, number]>) => TrendApiResponse.parse(api(names)).items;

  // Unit test: pickSuggestions returns the first 3 of 4 ranked names in the model's order.
  // Why: the UI shows exactly SUGGESTION_COUNT = 3 and must not reorder the model's ranking.
  it("keeps the model's order and takes the top 3", () => {
    const out = pickSuggestions(parse([["a1", 0.9], ["b2", 0.8], ["c3", 0.7], ["d4", 0.6]]));
    expect(out.map((s) => s.name)).toEqual(["a1", "b2", "c3"]);
  });

  // Unit test: pickSuggestions skips generic names (macos, numpy) and fills the 3 slots with the next ranked names.
  // Why: everyday software names show up every week but are not real AI trends.
  it("skips generic names and fills the slot with the next ranked name", () => {
    const out = pickSuggestions(parse([["macos", 0.95], ["qwen3.8", 0.9], ["numpy", 0.85], ["grpo", 0.8], ["o1", 0.7]]));
    expect(out.map((s) => s.name)).toEqual(["qwen3.8", "grpo", "o1"]);
    expect(GENERIC_NAMES.has("macos")).toBe(true);
  });

  // Unit test: pickSuggestions skips 'co2' like a generic name.
  // Why: regression - the name extraction once flagged CO2 as an AI name; it is now in GENERIC_NAMES.
  it("skips science terms the model mistakes for AI names (CO2)", () => {
    const out = pickSuggestions(parse([["qwen3-asr", 0.85], ["qwen3.8", 0.84], ["co2", 0.81], ["mamba3", 0.8]]));
    expect(out.map((s) => s.name)).toEqual(["qwen3-asr", "qwen3.8", "mamba3"]);
  });

  // Unit test: pickSuggestions drops case-insensitive repeats and returns fewer than 3 when names run out.
  // 'grpo' and 'GRPO' count once, and an empty list returns [].
  // Why: no duplicate suggestions in the UI and no crash when the API has few names.
  it("returns fewer than 3 when there are not enough names, and drops repeats", () => {
    expect(pickSuggestions(parse([["grpo", 0.9], ["GRPO", 0.8]])).map((s) => s.name)).toEqual(["grpo"]);
    expect(pickSuggestions([])).toEqual([]);
  });

  // Unit test: pickSuggestions uses the label of the first 'raises' reason, or null when there are no reasons.
  // Why: each suggestion explains why it is trending; a 'lowers' reason must not be shown as the explanation.
  it("explains a suggestion with the strongest reason that raised the score", () => {
    const [first] = pickSuggestions(parse([["grpo", 0.9]]));
    expect(first).toMatchObject({ display: "GRPO", score: 0.9, sources: ["arxiv", "github"], reason: "spread here from another platform" });
    const [none] = pickSuggestions(TrendApiResponse.parse({ as_of_week: "x", items: [item("grpo", 0.9, { reasons: [] })] }).items);
    expect(none.reason).toBeNull();
  });
});

// getTrendSuggestions(): calls the trend API with a 5-minute cache and error handling (fetch is mocked).
// Isolation tests.
describe("getTrendSuggestions", () => {
  // Isolation test: getTrendSuggestions returns DEMO_TRENDS when TREND_API_URL is empty.
  // The demo data must also pass the TrendSuggestions schema.
  // Why: the app must work in demo mode without the trend service, and the bundled data must stay valid.
  it("returns demo data when no trend API is configured", async () => {
    vi.stubEnv("TREND_API_URL", "");
    expect(await getTrendSuggestions()).toEqual(DEMO_TRENDS);
    expect(TrendSuggestions.parse(DEMO_TRENDS)).toEqual(DEMO_TRENDS);
    vi.unstubAllEnvs();
  });

  // Isolation test: getTrendSuggestions asks the fake API for the lasting view and reports its as-of week.
  // Requests /trends?view=lasting&limit=10, drops 'macos', returns mode 'live' and the API's as_of_week.
  // Why: fetching 10 > 3 leaves room to replace skipped generic names; the UI shows which week the data is from.
  it("asks the lasting view for more names than it shows, and reports the API's as-of week", async () => {
    const fetchImpl = okFetch(api([["macos", 0.99], ["a1", 0.9], ["b2", 0.8], ["c3", 0.7]]));
    const out = await getTrendSuggestions({ baseUrl: "https://trends.test", fetchImpl });
    const url = String(fetchImpl.mock.calls[0][0]);
    expect(url).toContain("https://trends.test/trends?");
    expect(url).toContain("view=lasting");
    expect(url).toContain("limit=10");
    expect(out.mode).toBe("live");
    expect(out.as_of_week).toBe("2026-11-09");
    expect(out.items.map((s) => s.name)).toEqual(["a1", "b2", "c3"]);
  });

  // Isolation test: getTrendSuggestions reuses its cache for 5 minutes and then fetches again.
  // With a fake clock, a call 4 minutes later uses the cache; after 6 minutes in total it fetches again.
  // Why: the 5-minute TTL limits load on the trend service while keeping the data fresh.
  it("caches for 5 minutes, then asks again", async () => {
    const fetchImpl = okFetch(api([["a1", 0.9]]));
    let t = 1_000_000;
    const opts = { baseUrl: "https://trends.test", fetchImpl, now: () => t };
    await getTrendSuggestions(opts);
    t += 4 * 60_000;
    await getTrendSuggestions(opts);
    expect(fetchImpl).toHaveBeenCalledTimes(1);
    t += 2 * 60_000;
    await getTrendSuggestions(opts);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  // Isolation test: getTrendSuggestions throws TrendsError for a network error, HTTP 503 or a wrongly shaped JSON body.
  // Why: a single error type lets the UI hide the trends row instead of crashing on a bad upstream.
  it("throws TrendsError when the service is down, errors, or answers something unexpected", async () => {
    const base = "https://trends.test";
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => { throw new Error("boom"); }) })).rejects.toBeInstanceOf(TrendsError);
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => new Response("no", { status: 503 })) })).rejects.toThrow("503");
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: okFetch({ hello: "world" }) })).rejects.toThrow("unexpected");
  });

  // Isolation test: getTrendSuggestions does not cache a failed (500) call, so the next call fetches again.
  // That next call succeeds.
  // Why: a short outage must not be cached and hide trends for 5 minutes.
  it("does not cache failures", async () => {
    const base = "https://trends.test";
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => new Response("no", { status: 500 })) })).rejects.toBeInstanceOf(TrendsError);
    const out = await getTrendSuggestions({ baseUrl: base, fetchImpl: okFetch(api([["a1", 0.9]])) });
    expect(out.items).toHaveLength(1);
  });
});
