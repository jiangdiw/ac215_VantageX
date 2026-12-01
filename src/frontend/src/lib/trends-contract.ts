/**
 * Trend suggestions: what the trend API returns (GET {TREND_API_URL}/trends, src/trend_api/README.md)
 * and the smaller shape the browser gets from GET /api/trends.
 */
import { z } from "zod";

/** One reason the trend model gives for a score (feature contribution to the log-odds). */
export const TrendReason = z.object({
  label: z.string(),
  effect: z.string(),
});

/** One entry of GET /trends. Unknown fields are ignored, so the API can add fields without breaking the app. */
export const TrendApiItem = z.object({
  name: z.string().min(1),
  display: z.string().min(1),
  source: z.string(),
  weeks_ago: z.number().int().nullable().default(null),
  lasting_score: z.number(),
  sources_last_4_weeks: z.array(z.string()).default([]),
  reasons: z.array(TrendReason).default([]),
});
export type TrendApiItem = z.infer<typeof TrendApiItem>;

export const TrendApiResponse = z.object({
  as_of_week: z.string(),
  items: z.array(TrendApiItem),
});
export type TrendApiResponse = z.infer<typeof TrendApiResponse>;

/** A name the user can click to start a post about it. */
export const TrendSuggestion = z.object({
  /** Canonical key (lower case). */
  name: z.string(),
  /** Name as people write it (e.g. "Qwen3.8"). */
  display: z.string(),
  /** Model score; ranks names, it is not a probability. */
  score: z.number(),
  /** Platforms where the name appeared in the last 4 weeks. */
  sources: z.array(z.string()),
  /** The strongest reason that raised the score, in plain words, if any. */
  reason: z.string().nullable(),
});
export type TrendSuggestion = z.infer<typeof TrendSuggestion>;

export const TrendSuggestions = z.object({
  mode: z.enum(["live", "demo"]),
  /** Week the scores describe (YYYY-MM-DD), straight from the trend API. */
  as_of_week: z.string(),
  items: z.array(TrendSuggestion),
});
export type TrendSuggestions = z.infer<typeof TrendSuggestions>;

/** What the browser is told when the trend service fails (GET /api/trends -> 502); the cause stays in the server log. */
export const TRENDS_UNAVAILABLE = "Trend suggestions are unavailable right now.";
