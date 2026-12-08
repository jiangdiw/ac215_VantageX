import "server-only";

import { DEMO_RADAR, DEMO_TRENDS } from "./trends-demo";
import {
  TrendApiDetail,
  TrendApiResponse,
  type RadarItem,
  type RadarSource,
  type TrendDetail,
  type TrendApiItem,
  type TrendRadar,
  type TrendSuggestion,
  type TrendSuggestions,
} from "./trends-contract";

export class TrendsError extends Error {}

/** How many suggestions the app shows. */
export const SUGGESTION_COUNT = 3;
/** Fetch more than we show, so skipped generic names can be replaced by the next ranked ones. */
const FETCH_LIMIT = 10;
const TTL_MS = 5 * 60_000;
const TIMEOUT_MS = 5_000;

/**
 * Common software and company names the name extraction picks up. They surface in the data every week,
 * but a post "about macOS" is not a trend post. Lower-case canonical keys, as the trend API returns them.
 */
export const GENERIC_NAMES = new Set(
  [
    "macos", "ios", "ipados", "windows", "linux", "ubuntu", "android", "chrome", "safari", "firefox",
    "numpy", "pandas", "scipy", "matplotlib", "python", "javascript", "typescript", "java", "rust",
    "docker", "kubernetes", "github", "gitlab", "google", "microsoft", "apple", "amazon", "nvidia", "meta",
    "api", "sdk", "cli", "gpu", "cpu", "http", "json", "html", "css", "sql",
    // Common science terms the model can mistake for an AI name (low counts from a near-zero baseline).
    "co2",
  ],
);

function suggestionOf(item: TrendApiItem): TrendSuggestion {
  const raised = item.reasons.find((r) => r.effect === "raises");
  return {
    name: item.name,
    display: item.display,
    score: item.lasting_score,
    sources: item.sources_last_4_weeks,
    reason: raised ? raised.label : null,
  };
}

/**
 * The top names of the model's ranking, in its order, without generic names and without repeats.
 * The trend API's "lasting" view already returns each name once, best first.
 */
export function pickSuggestions(items: TrendApiItem[], count = SUGGESTION_COUNT): TrendSuggestion[] {
  const seen = new Set<string>();
  const picked: TrendSuggestion[] = [];
  for (const item of items) {
    const key = item.name.toLowerCase();
    if (GENERIC_NAMES.has(key) || seen.has(key)) continue;
    seen.add(key);
    picked.push(suggestionOf(item));
    if (picked.length === count) break;
  }
  return picked;
}

let cached: { at: number; value: TrendSuggestions } | null = null;
const radarCache = new Map<RadarSource, { at: number; value: TrendRadar }>();
const listCache = new Map<string, { at: number; value: TrendList }>();

export function resetTrendCache() {
  cached = null;
  radarCache.clear();
  listCache.clear();
}

type Options = { baseUrl?: string; fetchImpl?: typeof fetch; now?: () => number };

/**
 * Suggestions from the trend API ({TREND_API_URL}/trends?view=lasting), cached for 5 minutes per server instance.
 * Without TREND_API_URL the bundled demo suggestions are returned. Throws TrendsError when the API is
 * unreachable or answers something unexpected; the UI then hides the row.
 */
export async function getTrendSuggestions(opts: Options = {}): Promise<TrendSuggestions> {
  const base = opts.baseUrl ?? process.env.TREND_API_URL;
  if (!base) return DEMO_TRENDS;
  const now = (opts.now ?? Date.now)();
  if (cached && now - cached.at < TTL_MS) return cached.value;

  const url = new URL("/trends", base);
  url.searchParams.set("view", "lasting");
  url.searchParams.set("limit", String(FETCH_LIMIT));
  let res: Response;
  try {
    res = await (opts.fetchImpl ?? fetch)(url, { signal: AbortSignal.timeout(TIMEOUT_MS), cache: "no-store" });
  } catch (err) {
    throw new TrendsError(`Trend service unreachable: ${(err as Error).message}`);
  }
  if (!res.ok) throw new TrendsError(`Trend service returned ${res.status}`);
  const parsed = TrendApiResponse.safeParse(await res.json().catch(() => null));
  if (!parsed.success) throw new TrendsError("Trend service returned an unexpected response");

  const value: TrendSuggestions = {
    mode: "live",
    as_of_week: parsed.data.as_of_week,
    items: pickSuggestions(parsed.data.items),
  };
  cached = { at: now, value };
  return value;
}

/** How many names the radar lists, how many of them get a line in the chart, and how many recent weeks it draws. */
export const RADAR_COUNT = 5;
export const RADAR_LINES = 3;
export const RADAR_WEEKS = 12;

/** GET a trend API path and validate it; TrendsError on network failure, non-2xx or an unexpected body. */
async function getJson<T>(url: URL, parse: (raw: unknown) => T | null, fetchImpl: typeof fetch): Promise<T> {
  let res: Response;
  try {
    res = await fetchImpl(url, { signal: AbortSignal.timeout(TIMEOUT_MS), cache: "no-store" });
  } catch (err) {
    throw new TrendsError(`Trend service unreachable: ${(err as Error).message}`);
  }
  if (!res.ok) throw new TrendsError(`Trend service returned ${res.status}`);
  const value = parse(await res.json().catch(() => null));
  if (value === null) throw new TrendsError("Trend service returned an unexpected response");
  return value;
}

/**
 * Weekly counts of one name for the radar: the chosen platform's counts, or every platform summed for "all".
 * Weeks with no entry count as 0.
 */
export function radarValues(detail: TrendApiDetail, source: RadarSource, weeks: number = RADAR_WEEKS): number[] {
  const n = detail.series_weeks.length;
  const rows = source === "all" ? Object.values(detail.weekly_docs) : [detail.weekly_docs[source] ?? []];
  const total = Array.from({ length: n }, (_, i) => rows.reduce((sum, row) => sum + (row[i] ?? 0), 0));
  return total.slice(Math.max(0, n - weeks));
}

/**
 * The trend radar for one platform: the model's top names that surfaced there (generic names skipped), and for the
 * first RADAR_LINES of them the weekly document counts over the last RADAR_WEEKS weeks from GET /trends/{name}.
 * A failed detail call only drops that name's line. Cached for 5 minutes per platform; without TREND_API_URL the
 * synthetic demo radar is returned. Throws TrendsError when the ranked list cannot be loaded.
 */
export async function getTrendRadar(source: RadarSource, opts: Options = {}): Promise<TrendRadar> {
  const base = opts.baseUrl ?? process.env.TREND_API_URL;
  if (!base) return { ...DEMO_RADAR, source };
  const now = (opts.now ?? Date.now)();
  const hit = radarCache.get(source);
  if (hit && now - hit.at < TTL_MS) return hit.value;
  const fetchImpl = opts.fetchImpl ?? fetch;

  const listUrl = new URL("/trends", base);
  listUrl.searchParams.set("view", "lasting");
  listUrl.searchParams.set("limit", String(FETCH_LIMIT * 2));
  if (source !== "all") listUrl.searchParams.set("source", source);
  const list = await getJson(listUrl, (raw) => TrendApiResponse.safeParse(raw).data ?? null, fetchImpl);
  const picked = pickSuggestions(list.items, RADAR_COUNT);

  let weeks: string[] = [];
  const items: RadarItem[] = await Promise.all(
    picked.map(async (s, i): Promise<RadarItem> => {
      if (i >= RADAR_LINES) return { ...s, values: null, since: since(list.items, s.name) };
      try {
        const detail = await getJson(
          new URL(`/trends/${encodeURIComponent(s.name)}`, base),
          (raw) => TrendApiDetail.safeParse(raw).data ?? null,
          fetchImpl,
        );
        if (!weeks.length) weeks = detail.series_weeks.slice(-RADAR_WEEKS);
        return { ...s, values: radarValues(detail, source), since: since(list.items, s.name) };
      } catch {
        return { ...s, values: null, since: since(list.items, s.name) };
      }
    }),
  );

  const value: TrendRadar = { mode: "live", as_of_week: list.as_of_week, source, weeks, items };
  radarCache.set(source, { at: now, value });
  return value;
}

/** The detected week of a name's first (best-ranked) entry in a ranked list, or null. */
function since(items: TrendApiItem[], name: string): string | null {
  return items.find((it) => it.name === name)?.detected_week ?? null;
}

/** Turn the trend API's name detail into what the trend page shows (best detection first, as the API ranks). */
export function toTrendDetail(d: TrendApiDetail, mode: TrendDetail["mode"] = "live"): TrendDetail {
  const best = d.entries[0];
  const weeks = d.series_weeks;
  const series = Object.fromEntries(
    Object.entries(d.weekly_docs).filter(([, v]) => v.some((x) => x > 0)),
  ) as Record<string, number[]>;
  return {
    mode,
    name: d.name,
    display: d.display,
    as_of_week: d.as_of_week,
    score: best?.lasting_score ?? 0,
    source: best?.source ?? "",
    detected_week: best?.detected_week ?? null,
    sources_last_4_weeks: best?.sources_last_4_weeks ?? [],
    reasons: [...(best?.reasons ?? [])].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution)),
    detections: d.entries.map((e) => ({ source: e.source, detected_week: e.detected_week, score: e.lasting_score })),
    weeks,
    series,
  };
}

/**
 * One name for the trend page, from GET {TREND_API_URL}/trends/{name}. Returns null when the trend API does not
 * know the name (404). Without TREND_API_URL a demo detail is built from the demo radar (null for other names).
 * Throws TrendsError when the trend API is unreachable or answers something unexpected.
 */
export async function getTrendDetail(name: string, opts: Options = {}): Promise<TrendDetail | null> {
  const base = opts.baseUrl ?? process.env.TREND_API_URL;
  if (!base) return demoDetail(name);
  const url = new URL(`/trends/${encodeURIComponent(name)}`, base);
  let res: Response;
  try {
    res = await (opts.fetchImpl ?? fetch)(url, { signal: AbortSignal.timeout(TIMEOUT_MS), cache: "no-store" });
  } catch (err) {
    throw new TrendsError(`Trend service unreachable: ${(err as Error).message}`);
  }
  if (res.status === 404) return null;
  if (!res.ok) throw new TrendsError(`Trend service returned ${res.status}`);
  const parsed = TrendApiDetail.safeParse(await res.json().catch(() => null));
  if (!parsed.success) throw new TrendsError("Trend service returned an unexpected response");
  return toTrendDetail(parsed.data);
}

/** Demo trend page data for a demo radar name (synthetic counts, labeled "Demo data" in the UI). */
function demoDetail(name: string): TrendDetail | null {
  const item = DEMO_RADAR.items.find((it) => it.name === name.toLowerCase());
  if (!item) return null;
  return {
    mode: "demo",
    name: item.name,
    display: item.display,
    as_of_week: "demo",
    score: item.score,
    source: item.sources[0] ?? "",
    detected_week: DEMO_RADAR.weeks[2],
    sources_last_4_weeks: item.sources,
    reasons: item.reason ? [{ label: item.reason, effect: "raises", contribution: 0.4 }] : [],
    detections: [{ source: item.sources[0] ?? "", detected_week: DEMO_RADAR.weeks[2], score: item.score }],
    weeks: DEMO_RADAR.weeks,
    series: { [item.sources[0] ?? "arxiv"]: item.values ?? [] },
  };
}

/** A ranked list for the Trend radar page: names in the model's order, with the week each first surfaced. */
export type TrendList = { mode: "live" | "demo"; as_of_week: string; total: number; items: Array<TrendSuggestion & { since: string | null }> };

/**
 * Ranked names from GET {TREND_API_URL}/trends: view "lasting" (every scored name, best first) or "new" (detected in
 * the as-of week). Generic names are skipped. Cached for 5 minutes per view and limit. Without TREND_API_URL the demo
 * names are returned. Throws TrendsError when the trend API fails.
 */
export async function getTrendList(view: "lasting" | "new", limit: number, opts: Options = {}): Promise<TrendList> {
  const base = opts.baseUrl ?? process.env.TREND_API_URL;
  if (!base) {
    const items = view === "new" ? [] : DEMO_RADAR.items.map(({ values, ...rest }) => (void values, rest));
    return { mode: "demo", as_of_week: "demo", total: items.length, items };
  }
  const now = (opts.now ?? Date.now)();
  const key = `${view}:${limit}`;
  const hit = listCache.get(key);
  if (hit && now - hit.at < TTL_MS) return hit.value;
  const url = new URL("/trends", base);
  url.searchParams.set("view", view);
  url.searchParams.set("limit", String(Math.min(100, limit + GENERIC_NAMES.size)));
  const list = await getJson(url, (raw) => TrendApiResponse.safeParse(raw).data ?? null, opts.fetchImpl ?? fetch);
  const items = pickSuggestions(list.items, limit).map((s) => ({ ...s, since: since(list.items, s.name) }));
  const value: TrendList = { mode: "live", as_of_week: list.as_of_week, total: items.length, items };
  listCache.set(key, { at: now, value });
  return value;
}
