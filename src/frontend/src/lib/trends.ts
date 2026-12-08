import "server-only";

import { DEMO_TRENDS } from "./trends-demo";
import {
  TrendApiResponse,
  type TrendApiItem,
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

export function resetTrendCache() {
  cached = null;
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
