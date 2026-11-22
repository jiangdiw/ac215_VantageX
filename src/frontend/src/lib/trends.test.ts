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

describe("pickSuggestions", () => {
  const parse = (names: Array<[string, number]>) => TrendApiResponse.parse(api(names)).items;

  it("keeps the model's order and takes the top 3", () => {
    const out = pickSuggestions(parse([["a1", 0.9], ["b2", 0.8], ["c3", 0.7], ["d4", 0.6]]));
    expect(out.map((s) => s.name)).toEqual(["a1", "b2", "c3"]);
  });

  it("skips generic names and fills the slot with the next ranked name", () => {
    const out = pickSuggestions(parse([["macos", 0.95], ["qwen3.8", 0.9], ["numpy", 0.85], ["grpo", 0.8], ["o1", 0.7]]));
    expect(out.map((s) => s.name)).toEqual(["qwen3.8", "grpo", "o1"]);
    expect(GENERIC_NAMES.has("macos")).toBe(true);
  });

  it("skips science terms the model mistakes for AI names (CO2)", () => {
    const out = pickSuggestions(parse([["qwen3-asr", 0.85], ["qwen3.8", 0.84], ["co2", 0.81], ["mamba3", 0.8]]));
    expect(out.map((s) => s.name)).toEqual(["qwen3-asr", "qwen3.8", "mamba3"]);
  });

  it("returns fewer than 3 when there are not enough names, and drops repeats", () => {
    expect(pickSuggestions(parse([["grpo", 0.9], ["GRPO", 0.8]])).map((s) => s.name)).toEqual(["grpo"]);
    expect(pickSuggestions([])).toEqual([]);
  });

  it("explains a suggestion with the strongest reason that raised the score", () => {
    const [first] = pickSuggestions(parse([["grpo", 0.9]]));
    expect(first).toMatchObject({ display: "GRPO", score: 0.9, sources: ["arxiv", "github"], reason: "spread here from another platform" });
    const [none] = pickSuggestions(TrendApiResponse.parse({ as_of_week: "x", items: [item("grpo", 0.9, { reasons: [] })] }).items);
    expect(none.reason).toBeNull();
  });
});

describe("getTrendSuggestions", () => {
  it("returns demo data when no trend API is configured", async () => {
    vi.stubEnv("TREND_API_URL", "");
    expect(await getTrendSuggestions()).toEqual(DEMO_TRENDS);
    expect(TrendSuggestions.parse(DEMO_TRENDS)).toEqual(DEMO_TRENDS);
    vi.unstubAllEnvs();
  });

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

  it("throws TrendsError when the service is down, errors, or answers something unexpected", async () => {
    const base = "https://trends.test";
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => { throw new Error("boom"); }) })).rejects.toBeInstanceOf(TrendsError);
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => new Response("no", { status: 503 })) })).rejects.toThrow("503");
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: okFetch({ hello: "world" }) })).rejects.toThrow("unexpected");
  });

  it("does not cache failures", async () => {
    const base = "https://trends.test";
    await expect(getTrendSuggestions({ baseUrl: base, fetchImpl: vi.fn(async () => new Response("no", { status: 500 })) })).rejects.toBeInstanceOf(TrendsError);
    const out = await getTrendSuggestions({ baseUrl: base, fetchImpl: okFetch(api([["a1", 0.9]])) });
    expect(out.items).toHaveLength(1);
  });
});
