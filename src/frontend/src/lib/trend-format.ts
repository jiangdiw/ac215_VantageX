/** Small formatting helpers for trend UI, shared by server pages and client components. */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-09-21" -> "Sep 21" (dates are week Mondays, read as calendar dates, not converted to a time zone). */
export function weekLabel(iso: string) {
  const [, m, d] = iso.split("-").map(Number);
  return m && d ? `${MONTHS[m - 1]} ${d}` : iso;
}

/** Link that opens the studio with a starter idea for this name (the same sentence the trending row uses). */
export function draftHref(display: string) {
  return `/ideas?idea=${encodeURIComponent(`Write a post about ${display}`)}`;
}

/** The trend page of a name. */
export function trendHref(name: string) {
  return `/trends/${encodeURIComponent(name)}`;
}

/**
 * Change in weekly mentions: the sum of the last `span` weeks divided by the `span` weeks before. "new" when there
 * were no earlier mentions but recent ones; null when there is too little data or no mentions at all.
 */
export function momentum(values: number[], span = 4): number | "new" | null {
  if (values.length < 2 * span) return null;
  const recent = values.slice(-span).reduce((a, b) => a + b, 0);
  const before = values.slice(-2 * span, -span).reduce((a, b) => a + b, 0);
  if (before === 0) return recent > 0 ? "new" : null;
  return recent / before;
}

/** Momentum as a short label: "2.3×", "New", or a dash when there is too little data. */
export function momentumText(values: number[]): string {
  const m = momentum(values);
  if (m === null) return "—";
  if (m === "new") return "New";
  return `${m.toFixed(1)}×`;
}
