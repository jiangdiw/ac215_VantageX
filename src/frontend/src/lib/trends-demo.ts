/**
 * Demo trend suggestions (no trend API configured). Synthetic names, labeled "Demo data" in the UI,
 * the same way the demo retrieval works without a backend.
 */
import type { TrendRadar, TrendSuggestions } from "./trends-contract";

export const DEMO_TRENDS: TrendSuggestions = {
  mode: "demo",
  as_of_week: "demo",
  items: [
    { name: "sparserl", display: "SparseRL", score: 0.81, sources: ["arxiv", "github"], reason: "spread here from another platform" },
    { name: "tabzoo", display: "TabZoo", score: 0.64, sources: ["github", "huggingface"], reason: "many Hugging Face mentions in the last 4 weeks" },
    { name: "wmt26", display: "WMT26", score: 0.52, sources: ["arxiv", "hackernews"], reason: "many Hacker News mentions in the last 4 weeks" },
  ],
};

const DEMO_WEEKS = ["2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09"];

/** Demo trend radar: the demo names with made-up weekly counts; the same for every platform. */
export const DEMO_RADAR: TrendRadar = {
  mode: "demo",
  as_of_week: "demo",
  source: "all",
  weeks: DEMO_WEEKS,
  items: [
    { ...DEMO_TRENDS.items[0], values: [0, 1, 3, 4, 7, 9, 12, 15], since: "2026-10-05" },
    { ...DEMO_TRENDS.items[1], values: [2, 2, 3, 5, 4, 6, 8, 9], since: "2026-10-05" },
    { ...DEMO_TRENDS.items[2], values: [1, 0, 1, 2, 3, 3, 5, 6], since: "2026-10-05" },
  ],
};
