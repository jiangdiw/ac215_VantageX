/** Small formatting helpers for trend UI, shared by server pages and client components. */

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-09-21" -> "Sep 21" (dates are week Mondays, read as calendar dates, not converted to a time zone). */
export function weekLabel(iso: string) {
  const [, m, d] = iso.split("-").map(Number);
  return m && d ? `${MONTHS[m - 1]} ${d}` : iso;
}

/** An ISO date shifted by `days`, as a UTC calendar date; null when `iso` is not YYYY-MM-DD. */
function shiftDays(iso: string, days: number): Date | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  if (!m) return null;
  return new Date(Date.UTC(+m[1], +m[2] - 1, +m[3] + days));
}

/**
 * A Monday-to-Sunday week from its Monday: "2026-11-16" -> "Nov 16–22", "2026-11-30" -> "Nov 30–Dec 6".
 * The trend data counts whole weeks, so a bare Monday ("Nov 16") reads as if the data stopped that day.
 */
export function weekRangeLabel(iso: string) {
  const start = shiftDays(iso, 0);
  const end = shiftDays(iso, 6);
  if (!start || !end) return iso;
  const s = `${MONTHS[start.getUTCMonth()]} ${start.getUTCDate()}`;
  const sameMonth = start.getUTCMonth() === end.getUTCMonth();
  return `${s}–${sameMonth ? "" : `${MONTHS[end.getUTCMonth()]} `}${end.getUTCDate()}`;
}

/**
 * The last day the trend data covers, from the trend API's `as_of_week`: "2026-11-23" -> "Nov 22".
 * `as_of_week` is the week after the newest complete week (the week new names are flagged in, which has no counts
 * yet), so the data ends the Sunday before it. Anything that is not a date (e.g. "demo") is returned unchanged.
 */
export function dataThroughLabel(asOfWeek: string) {
  const end = shiftDays(asOfWeek, -1);
  return end ? `${MONTHS[end.getUTCMonth()]} ${end.getUTCDate()}` : asOfWeek;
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
