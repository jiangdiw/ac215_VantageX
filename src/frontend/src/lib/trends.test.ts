import { beforeEach, describe, expect, it, vi } from "vitest";

import { DEMO_TRENDS } from "./trends-demo";
import { TrendApiResponse, TrendRadar, TrendSuggestions } from "./trends-contract";
import { DEMO_RADAR } from "./trends-demo";
import {
  GENERIC_NAMES,
  getTrendDetail,
  getTrendList,
  getTrendRadar,
  getTrendSuggestions,
  pickSuggestions,
  RADAR_LINES,
  RADAR_WEEKS,
  radarValues,
  resetTrendCache,
  TrendsError,
} from "./trends";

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

/** GET /trends/{name} as the trend API returns it: 14 weeks, synthetic counts. */
const detail = (name: string, docs: Record<string, number[]>) => ({
  name,
  display: name.toUpperCase(),
  as_of_week: "2026-11-09",
  best_score: 0.9,
  entries: [],
  series_weeks: Array.from({ length: 14 }, (_, i) => `2026-08-${String(i + 10).padStart(2, "0")}`),
  weekly_docs: docs,
});

/** A fake trend API: /trends answers with `names`, /trends/{name} with a detail, `fail` names answer 500. */
function radarFetch(names: Array<[string, number]>, fail: string[] = []) {
  return vi.fn(async (input: RequestInfo | URL) => {
    const url = new URL(String(input));
    if (url.pathname === "/trends") return new Response(JSON.stringify(api(names)), { status: 200 });
    const name = decodeURIComponent(url.pathname.split("/").pop()!);
    if (fail.includes(name)) return new Response("{}", { status: 500 });
    const ones = Array(14).fill(1);
    return new Response(JSON.stringify(detail(name, { arxiv: ones, github: ones.map((v, i) => v + i) })), { status: 200 });
  });
}

// radarValues(): turns one name's per-platform weekly counts into the radar's line. Unit tests.
describe("radarValues", () => {
  // Unit test: radarValues sums every platform for "all", takes one platform otherwise, and keeps the last weeks only.
  // Why: the platform picker must change which counts are drawn, and the chart shows a fixed number of recent weeks.
  it("sums or picks a platform and keeps the last RADAR_WEEKS weeks", () => {
    const d = detail("x", { arxiv: Array(14).fill(1), github: Array(14).fill(2) });
    expect(radarValues(d, "all")).toEqual(Array(RADAR_WEEKS).fill(3));
    expect(radarValues(d, "github")).toEqual(Array(RADAR_WEEKS).fill(2));
    expect(radarValues(d, "hackernews")).toEqual(Array(RADAR_WEEKS).fill(0));
  });
});

// getTrendRadar(): the overview's trend radar from the trend API (fetch faked). Isolation tests.
describe("getTrendRadar", () => {
  // Isolation test: without TREND_API_URL getTrendRadar returns the demo radar for the asked platform, with no request.
  // Why: local runs and previews have no trend API; the card must still render, labeled as demo data.
  it("returns the demo radar without a trend API", async () => {
    const fetchImpl = vi.fn();
    const out = await getTrendRadar("github", { baseUrl: "", fetchImpl });
    expect(out).toEqual({ ...DEMO_RADAR, source: "github" });
    expect(TrendRadar.safeParse(out).success).toBe(true);
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  // Isolation test: getTrendRadar asks for the platform's ranked names, skips generic ones, and fetches weekly counts
  // only for the names that get a line.
  // Why: the platform filter must reach the trend API, and the number of detail calls must stay bounded.
  it("filters by platform and loads counts for the charted names", async () => {
    const fetchImpl = radarFetch([["macos", 0.99], ["a1", 0.9], ["b2", 0.8], ["c3", 0.7], ["d4", 0.6], ["e5", 0.5], ["f6", 0.4]]);
    const out = await getTrendRadar("github", { baseUrl: "http://trend", fetchImpl });
    const list = new URL(String(fetchImpl.mock.calls[0][0]));
    expect(list.searchParams.get("source")).toBe("github");
    expect(list.searchParams.get("view")).toBe("lasting");
    expect(out.items.map((i) => i.name)).toEqual(["a1", "b2", "c3", "d4", "e5"]);
    expect(out.items.filter((i) => i.values).length).toBe(RADAR_LINES);
    expect(out.items[0].values).toEqual(Array.from({ length: RADAR_WEEKS }, (_, i) => 1 + i + 2)); // github only, last weeks
    expect(out.weeks.length).toBe(RADAR_WEEKS);
    expect(fetchImpl).toHaveBeenCalledTimes(1 + RADAR_LINES);
  });

  // Isolation test: "all" sends no platform filter; a failing detail call drops only that name's line.
  // Why: one bad name must not hide the whole radar.
  it("keeps the radar when one name's counts fail", async () => {
    const fetchImpl = radarFetch([["a1", 0.9], ["b2", 0.8]], ["a1"]);
    const out = await getTrendRadar("all", { baseUrl: "http://trend", fetchImpl });
    expect(new URL(String(fetchImpl.mock.calls[0][0])).searchParams.has("source")).toBe(false);
    expect(out.items[0].values).toBeNull();
    expect(out.items[1].values).toEqual(Array(RADAR_WEEKS).fill(0).map((_, i) => 1 + (1 + i + 2)));
  });

  // Isolation test: answers are cached per platform for 5 minutes; a failing ranked list throws TrendsError.
  // Why: the overview must not call the trend API on every visit, and outages must reach the route as TrendsError.
  it("caches per platform and reports outages", async () => {
    const fetchImpl = radarFetch([["a1", 0.9]]);
    const now = vi.fn(() => 1_000);
    await getTrendRadar("arxiv", { baseUrl: "http://trend", fetchImpl, now });
    await getTrendRadar("arxiv", { baseUrl: "http://trend", fetchImpl, now });
    expect(fetchImpl).toHaveBeenCalledTimes(2); // one list + one detail, then served from cache
    await getTrendRadar("github", { baseUrl: "http://trend", fetchImpl, now });
    expect(fetchImpl).toHaveBeenCalledTimes(4);

    const down = vi.fn(async () => new Response("{}", { status: 503 }));
    await expect(getTrendRadar("huggingface", { baseUrl: "http://trend", fetchImpl: down })).rejects.toBeInstanceOf(TrendsError);
  });
});

// getTrendDetail(): one name for the trend page (fetch faked). Isolation tests.
describe("getTrendDetail", () => {
  /** A /trends/{name} body: two detections (best first), reasons out of order, a silent platform. */
  const body = () => ({
    ...detail("qwen3-asr", { arxiv: [0, 1, 2], github: [0, 0, 0], huggingface: [3, 4, 5] }),
    series_weeks: ["2026-10-26", "2026-11-02", "2026-11-09"],
    entries: [
      item("qwen3-asr", 0.85, {
        source: "huggingface",
        detected_week: "2026-09-28",
        reasons: [
          { feature: "a", label: "name is an acronym", effect: "lowers", contribution: -0.1 },
          { feature: "b", label: "has appeared on many sources", effect: "raises", contribution: 0.6 },
        ],
      }),
      item("qwen3-asr", 0.4, { source: "arxiv", detected_week: "2026-10-12" }),
    ],
  });

  // Isolation test: getTrendDetail maps the best detection, sorts reasons by strength, lists every detection and
  // drops platforms with no mentions.
  // Why: the trend page explains the model's score for the name's best detection and charts only active platforms.
  it("maps the name detail for the trend page", async () => {
    const fetchImpl = okFetch(body());
    const out = (await getTrendDetail("Qwen3-ASR", { baseUrl: "http://trend", fetchImpl }))!;
    expect(String(fetchImpl.mock.calls[0][0])).toBe("http://trend/trends/Qwen3-ASR");
    expect([out.score, out.source, out.detected_week]).toEqual([0.85, "huggingface", "2026-09-28"]);
    expect(out.reasons.map((r) => r.label)).toEqual(["has appeared on many sources", "name is an acronym"]);
    expect(out.detections).toEqual([
      { source: "huggingface", detected_week: "2026-09-28", score: 0.85 },
      { source: "arxiv", detected_week: "2026-10-12", score: 0.4 },
    ]);
    expect(Object.keys(out.series)).toEqual(["arxiv", "huggingface"]);
  });

  // Isolation test: an unknown name gives null (404), an outage throws TrendsError, and without a trend API only the
  // demo names have a page.
  // Why: the page shows "not found" for unknown names and a plain message during outages, never a crash.
  it("handles unknown names, outages and demo mode", async () => {
    const notFound = vi.fn(async () => new Response("{}", { status: 404 }));
    expect(await getTrendDetail("nope", { baseUrl: "http://trend", fetchImpl: notFound })).toBeNull();
    const down = vi.fn(async () => new Response("{}", { status: 500 }));
    await expect(getTrendDetail("x", { baseUrl: "http://trend", fetchImpl: down })).rejects.toBeInstanceOf(TrendsError);
    expect((await getTrendDetail("SparseRL", { baseUrl: "" }))?.mode).toBe("demo");
    expect(await getTrendDetail("qwen3-asr", { baseUrl: "" })).toBeNull();
  });
});

// getTrendList(): the full ranking and the new names for the Trend radar page (fetch faked). Isolation tests.
describe("getTrendList", () => {
  // Isolation test: getTrendList asks for the chosen view, skips generic names, keeps the model's order, caps the
  // count and adds the week each name surfaced; without a trend API it returns the demo names (none are "new").
  // Why: the Trend radar page lists the model's ranking as is, minus names that are not AI trends.
  it("lists ranked names for a view", async () => {
    const body = api([["macos", 0.99], ["a1", 0.9], ["b2", 0.8], ["c3", 0.7]]);
    body.items[1].detected_week = "2026-09-28";
    const fetchImpl = okFetch(body);
    const out = await getTrendList("new", 2, { baseUrl: "http://trend", fetchImpl });
    expect(new URL(String(fetchImpl.mock.calls[0][0])).searchParams.get("view")).toBe("new");
    expect(out.items.map((i) => [i.name, i.since])).toEqual([["a1", "2026-09-28"], ["b2", "2026-11-02"]]);
    expect((await getTrendList("lasting", 5, { baseUrl: "" })).items.map((i) => i.name)).toEqual(DEMO_RADAR.items.map((i) => i.name));
    expect((await getTrendList("new", 5, { baseUrl: "" })).items).toEqual([]);
  });
});
