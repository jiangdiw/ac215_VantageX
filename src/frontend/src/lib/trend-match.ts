/**
 * "For you": which trending names appear in the user's own sources and topics. Plain keyword matching on the
 * source text already stored in Postgres (no embeddings, no external calls); runs on the server.
 */

/** One place a trend name was found: a source (by title) or the profile's topics. */
export type TrendMatch = {
  kind: "source" | "topics";
  /** Source title, or "Your topics". */
  title: string;
  material_id: string | null;
  /** How often the name occurs there. */
  count: number;
};

/** A source to search: its id, title and full text. */
export type MatchSource = { material_id: string; title: string; text: string };

/** Fewest letters and digits a name needs to be matched; shorter names ("S1", "2.x") match too much by chance. */
export const MIN_NAME_CHARS = 3;

/**
 * A case-insensitive pattern for a name as people write it: its letter/digit runs in order, with an optional space,
 * dot, dash or underscore between them ("Qwen3.8" also finds "qwen3 8" and "Qwen-3.8"), not inside a longer word.
 * Null when the name is too short to match reliably.
 */
export function namePattern(name: string): RegExp | null {
  const parts = name.toLowerCase().split(/[^a-z0-9]+/).filter(Boolean);
  if (parts.join("").length < MIN_NAME_CHARS) return null;
  const body = parts.map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[\\s._-]?");
  return new RegExp(`(?<![a-z0-9])${body}(?![a-z0-9])`, "gi");
}

/** How often any spelling of the name (its display form or its key) occurs in `text`. */
export function countName(text: string, spellings: string[]): number {
  const seen = new Set<string>();
  let best = 0;
  for (const s of spellings) {
    const re = namePattern(s);
    if (!re || seen.has(re.source)) continue;
    seen.add(re.source);
    best = Math.max(best, text.match(re)?.length ?? 0);
  }
  return best;
}

/**
 * The trends that occur in the user's sources or topics, each with where it was found. Names found in more sources
 * come first; ties keep the trend model's order. Trends found nowhere are left out.
 */
export function matchTrends<T extends { name: string; display: string }>(
  trends: T[],
  sources: MatchSource[],
  topics: string,
): Array<T & { matches: TrendMatch[] }> {
  const out: Array<T & { matches: TrendMatch[]; rank: number }> = [];
  trends.forEach((t, rank) => {
    const spellings = [t.display, t.name];
    const matches: TrendMatch[] = [];
    for (const s of sources) {
      const count = countName(s.text, spellings) + countName(s.title, spellings);
      if (count) matches.push({ kind: "source", title: s.title, material_id: s.material_id, count });
    }
    const inTopics = topics ? countName(topics, spellings) : 0;
    if (inTopics) matches.push({ kind: "topics", title: "Your topics", material_id: null, count: inTopics });
    if (matches.length) out.push({ ...t, matches: matches.sort((a, b) => b.count - a.count), rank });
  });
  out.sort((a, b) => b.matches.length - a.matches.length || a.rank - b.rank);
  return out.map(({ rank, ...rest }) => (void rank, rest as T & { matches: TrendMatch[] }));
}

/** "Judge paper (3×), Your topics": where a name was found, for one line of UI. */
export function matchSummary(matches: TrendMatch[]): string {
  return matches.map((m) => (m.count > 1 ? `${m.title} (${m.count}×)` : m.title)).join(", ");
}
