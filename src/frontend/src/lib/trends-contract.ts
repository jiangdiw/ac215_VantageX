/**
 * Trend suggestions: what the trend API returns (GET {TREND_API_URL}/trends, src/trend_api/README.md)
 * and the smaller shape the browser gets from GET /api/trends.
 */
import { z } from "zod";

/** One reason the trend model gives for a score (feature contribution to the log-odds). */
export const TrendReason = z.object({
  label: z.string(),
  effect: z.string(),
  /** Contribution to the model's log-odds (positive raises the score). */
  contribution: z.number().default(0),
});

/** One entry of GET /trends. Unknown fields are ignored, so the API can add fields without breaking the app. */
export const TrendApiItem = z.object({
  name: z.string().min(1),
  display: z.string().min(1),
  source: z.string(),
  weeks_ago: z.number().int().nullable().default(null),
  /** Monday of the week the name's burst was detected on `source`. */
  detected_week: z.string().nullable().default(null),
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
  /** Set when the name appears in the user's own sources or topics: where ("Judge paper (3×)"). */
  match: z.string().optional(),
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

/** Sources the trend radar can filter on; "all" sums every platform. The trend API's `source` filter takes the others. */
export const RADAR_SOURCES = ["all", "arxiv", "hackernews", "github", "huggingface"] as const;
export const RadarSource = z.enum(RADAR_SOURCES);
export type RadarSource = z.infer<typeof RadarSource>;

/** Platform names as the UI writes them. */
export const SOURCE_LABELS: Record<string, string> = {
  all: "All",
  arxiv: "arXiv",
  hackernews: "Hacker News",
  github: "GitHub",
  huggingface: "Hugging Face",
  bluesky: "Bluesky",
};

/** GET {TREND_API_URL}/trends/{name}: weekly document counts per platform (counts only, no item text). */
export const TrendApiDetail = z.object({
  name: z.string(),
  display: z.string(),
  as_of_week: z.string().default(""),
  entries: z.array(TrendApiItem).default([]),
  series_weeks: z.array(z.string()),
  weekly_docs: z.record(z.string(), z.array(z.number())),
});
export type TrendApiDetail = z.infer<typeof TrendApiDetail>;

/** One radar name: a suggestion plus its weekly counts (null when the detail call failed). */
export const RadarItem = TrendSuggestion.extend({
  values: z.array(z.number()).nullable(),
  /** Week the name first surfaced (best detection), if known. */
  since: z.string().nullable().default(null),
});
export type RadarItem = z.infer<typeof RadarItem>;

/** What the browser gets from GET /api/trends/radar?source=... */
export const TrendRadar = z.object({
  mode: z.enum(["live", "demo"]),
  as_of_week: z.string(),
  source: RadarSource,
  /** Monday of each week in `values` (YYYY-MM-DD), oldest first. */
  weeks: z.array(z.string()),
  items: z.array(RadarItem),
});
export type TrendRadar = z.infer<typeof TrendRadar>;

/** Everything the trend page (/trends/[name]) shows about one name. */
export type TrendDetail = {
  mode: "live" | "demo";
  name: string;
  display: string;
  as_of_week: string;
  /** Best (highest) score among the name's detections. */
  score: number;
  /** Where and when the best detection happened. */
  source: string;
  detected_week: string | null;
  sources_last_4_weeks: string[];
  /** The model's top reasons for the best detection, strongest first. */
  reasons: Array<{ label: string; effect: string; contribution: number }>;
  detections: Array<{ source: string; detected_week: string | null; score: number }>;
  /** Week Mondays (oldest first) and weekly mention counts per platform over them. */
  weeks: string[];
  series: Record<string, number[]>;
};
