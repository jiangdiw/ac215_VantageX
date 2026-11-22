/**
 * Demo trend suggestions (no trend API configured). Synthetic names, labeled "Demo data" in the UI,
 * the same way the demo retrieval works without a backend.
 */
import type { TrendSuggestions } from "./trends-contract";

export const DEMO_TRENDS: TrendSuggestions = {
  mode: "demo",
  as_of_week: "demo",
  items: [
    { name: "sparserl", display: "SparseRL", score: 0.81, sources: ["arxiv", "github"], reason: "spread here from another platform" },
    { name: "tabzoo", display: "TabZoo", score: 0.64, sources: ["github", "huggingface"], reason: "many Hugging Face mentions in the last 4 weeks" },
    { name: "wmt26", display: "WMT26", score: 0.52, sources: ["arxiv", "hackernews"], reason: "many Hacker News mentions in the last 4 weeks" },
  ],
};
