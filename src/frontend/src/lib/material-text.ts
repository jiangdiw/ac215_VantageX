import { MAX_SOURCE_CHARS } from "./materials-contract";

/** Text-only helpers for sources, free of server code so they can be unit-tested and shared. */

/**
 * Normalizes text before it is stored: unified line breaks, no NUL or other control characters
 * (PostgreSQL text cannot hold NUL), no trailing spaces, at most one blank line in a row.
 */
export function cleanText(raw: string): string {
  return raw
    .replace(/\r\n?/g, "\n")
    .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, "")
    .replace(/[ \t]+$/gm, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

/** Cuts text at `limit` characters, preferring the end of a paragraph or sentence, and says whether it did. */
export function limitText(text: string, limit: number = MAX_SOURCE_CHARS): { text: string; truncated: boolean } {
  if (text.length <= limit) return { text, truncated: false };
  const head = text.slice(0, limit);
  const floor = Math.floor(limit * 0.9);
  const cut = Math.max(head.lastIndexOf("\n\n"), head.lastIndexOf(". "));
  return { text: (cut >= floor ? head.slice(0, cut + 1) : head).trimEnd(), truncated: true };
}

export type SourceText = { material_id: string; title: string; text: string };

/**
 * Fits the sources of one draft request into `budget` characters in total. Short sources stay whole and
 * the long ones share what is left equally, each cut at a paragraph or sentence end. `cut` lists the
 * titles of the sources that were shortened, so the page can say so.
 */
export function fitSources(
  sources: SourceText[],
  budget: number = MAX_SOURCE_CHARS,
): { sources: SourceText[]; cut: string[] } {
  if (sources.reduce((n, s) => n + s.text.length, 0) <= budget) return { sources, cut: [] };
  const allowed = sources.map(() => 0);
  let left = budget;
  sources
    .map((s, i) => i)
    .sort((a, b) => sources[a].text.length - sources[b].text.length)
    .forEach((i, rank, order) => {
      allowed[i] = Math.min(sources[i].text.length, Math.floor(left / (order.length - rank)));
      left -= allowed[i];
    });
  const cut: string[] = [];
  const fitted: SourceText[] = [];
  sources.forEach((s, i) => {
    if (allowed[i] >= s.text.length) return void fitted.push(s);
    cut.push(s.title);
    const text = limitText(s.text, allowed[i]).text;
    if (text) fitted.push({ ...s, text });
  });
  return { sources: fitted, cut };
}

/** A default title from a file name or link: "2401.01234.pdf" -> "2401.01234". */
export function titleFromName(name: string): string {
  return name.replace(/\.pdf$/i, "").trim().slice(0, 200) || "Untitled";
}
