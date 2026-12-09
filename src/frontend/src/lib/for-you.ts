import "server-only";

import { allSourceTexts } from "./materials";
import { matchTrends, type TrendMatch } from "./trend-match";
import { getTrendList, type TrendList } from "./trends";

/** How many ranked names are checked against the user's sources. */
export const FOR_YOU_POOL = 100;

export type ForYouItem = TrendList["items"][number] & { matches: TrendMatch[] };
export type ForYou = {
  mode: TrendList["mode"];
  as_of_week: string;
  /** How many sources and ranked names were compared. */
  sources_checked: number;
  names_checked: number;
  items: ForYouItem[];
};

/**
 * Trends that appear in this user's sources or profile topics: the trend model's top FOR_YOU_POOL names, matched by
 * keyword against the source text in Postgres (internal sources included; nothing leaves the server). Throws
 * TrendsError when the trend API fails.
 */
export async function getTrendsForUser(userId: string, topics: string): Promise<ForYou> {
  const [list, sources] = await Promise.all([getTrendList("lasting", FOR_YOU_POOL), allSourceTexts(userId)]);
  return {
    mode: list.mode,
    as_of_week: list.as_of_week,
    sources_checked: sources.length,
    names_checked: list.items.length,
    items: matchTrends(list.items, sources, topics),
  };
}
