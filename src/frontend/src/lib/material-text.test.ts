import { describe, expect, it } from "vitest";

import { cleanText, fitSources, limitText, titleFromName, type SourceText } from "./material-text";
import { ACCEPT, MAX_SOURCE_CHARS, isSupportedFile } from "./materials-contract";

// cleanText(): normalizes text extracted from uploaded PDFs before it is stored in the database. Unit tests.
describe("cleanText", () => {
  // Unit test: cleanText turns \r\n and lone \r into \n and trims outer whitespace.
  // Why: PDFs from different OS/tools mix line endings; stored text and char counts must be consistent.
  it("unifies line breaks and trims", () => {
    expect(cleanText("  a\r\nb\rc  ")).toBe("a\nb\nc");
  });

  // Unit test: cleanText removes NUL (\u0000) and BEL (\u0007) while keeping tab and newline.
  // Why: PostgreSQL text columns cannot store NUL, so the insert would fail; tabs/newlines carry layout.
  it("drops NUL and other control characters but keeps tabs and line breaks", () => {
    expect(cleanText("a\u0000b\u0007c\td\ne")).toBe("abc\td\ne");
  });

  // Unit test: cleanText strips trailing spaces/tabs and collapses runs of 3+ newlines to one blank line.
  // Why: PDF extraction adds lots of padding that would waste the character budget sent to the LLM.
  it("removes trailing spaces and collapses blank lines", () => {
    expect(cleanText("one  \n\n\n\n\ntwo \t\n")).toBe("one\n\ntwo");
  });

  // Unit test: cleanText turns input made only of whitespace and control characters into an empty string.
  // Why: pdfToText relies on an empty result to detect scanned PDFs without a text layer (422 error).
  it("returns an empty string for blank text", () => {
    expect(cleanText(" \n\t \u0000 ")).toBe("");
  });
});

// limitText(): caps one source's text at a character limit and reports whether it was truncated. Unit tests.
describe("limitText", () => {
  // Unit test: limitText leaves text at or under the limit unchanged with truncated=false.
  // Includes the boundary case of exactly 100 chars with limit 100.
  // Why: guards an off-by-one that would cut, or wrongly flag as cut, text that already fits.
  it("leaves short text alone", () => {
    expect(limitText("short", 100)).toEqual({ text: "short", truncated: false });
    expect(limitText("x".repeat(100), 100).truncated).toBe(false);
  });

  // Unit test: limitText cuts 250 chars without a sentence break to exactly 100 and sets truncated=true.
  // Why: the hard cap must hold even without a good cut point; the UI shows a 'truncated' note from the flag.
  it("cuts at the limit and says so", () => {
    const out = limitText("x".repeat(250), 100);
    expect(out.truncated).toBe(true);
    expect(out.text).toHaveLength(100);
  });

  // Unit test: limitText cuts right after a '. ' that falls in the last 10% before the limit.
  // Why: ending on a whole sentence gives the LLM cleaner context than a mid-word cut.
  it("prefers the end of a paragraph or sentence near the limit", () => {
    const text = `${"a".repeat(94)}. Next sentence that is cut off here and more words after`;
    const out = limitText(text, 100);
    expect(out.truncated).toBe(true);
    expect(out.text.endsWith("a.")).toBe(true);
  });

  // Unit test: limitText defaults to MAX_SOURCE_CHARS, which is pinned at 100,000.
  // Why: catches accidental changes to the per-source budget (LLM cost / dropped content).
  it("uses the per-source limit by default", () => {
    expect(limitText("x".repeat(MAX_SOURCE_CHARS + 1)).text).toHaveLength(MAX_SOURCE_CHARS);
    expect(MAX_SOURCE_CHARS).toBe(100_000);
  });
});

// titleFromName(): default title for an uploaded file or a downloaded link. Unit tests.
describe("titleFromName", () => {
  // Unit test: titleFromName strips .pdf in any case and falls back to 'Untitled' when empty.
  // 'My Paper.PDF' -> 'My Paper'.
  // Why: every source needs a readable, non-empty title in the materials list.
  it("drops the .pdf extension and trims", () => {
    expect(titleFromName("2401.01234.pdf")).toBe("2401.01234");
    expect(titleFromName("My Paper.PDF")).toBe("My Paper");
    expect(titleFromName("  .pdf")).toBe("Untitled");
  });
});

// isSupportedFile() / ACCEPT (materials-contract.ts): which file types the upload form accepts. Unit tests.
describe("upload types", () => {
  // Unit test: isSupportedFile accepts only .pdf names (any case) and ACCEPT lists no txt/md types.
  // notes.txt, notes.md, paper.pdf.exe and 'pdf' fail.
  // Why: the server only parses PDFs; the double-extension case blocks disguised executables.
  it("accepts PDF files only", () => {
    expect(isSupportedFile("paper.pdf")).toBe(true);
    expect(isSupportedFile("PAPER.PDF")).toBe(true);
    for (const name of ["notes.txt", "notes.md", "paper.pdf.exe", "pdf"]) expect(isSupportedFile(name)).toBe(false);
    expect(ACCEPT).not.toMatch(/txt|md/);
  });
});

// fitSources(): fits all sources of one draft request into a shared character budget for the LLM prompt.
// Unit tests.
describe("fitSources", () => {
  const src = (id: string, n: number): SourceText => ({ material_id: id, title: `T${id}`, text: "word ".repeat(n / 5).trim() });
  const total = (xs: SourceText[]) => xs.reduce((n, s) => n + s.text.length, 0);

  // Unit test: fitSources returns two 500-char sources under a 1000 budget unchanged with an empty cut list.
  // Why: nothing may be shortened (or reported as shortened) when everything already fits.
  it("passes everything through when it fits", () => {
    const xs = [src("a", 500), src("b", 500)];
    expect(fitSources(xs, 1000)).toEqual({ sources: xs, cut: [] });
  });

  // Unit test: fitSources keeps a short source whole and splits the remaining budget about equally between long ones.
  // Budget 4000 with 100/6000/6000-char sources.
  // Why: fairness - one huge PDF must not crowd out the others; cut titles ('Tb', 'Tc') are shown to the user.
  it("keeps short sources whole and shares the rest between the long ones", () => {
    const xs = [src("a", 100), src("b", 6000), src("c", 6000)];
    const out = fitSources(xs, 4000);
    expect(out.sources[0]).toEqual(xs[0]);
    expect(out.cut).toEqual(["Tb", "Tc"]);
    expect(total(out.sources)).toBeLessThanOrEqual(4000);
    const [, b, c] = out.sources.map((s) => s.text.length);
    expect(Math.abs(b - c)).toBeLessThan(10);
    expect(Math.min(b, c)).toBeGreaterThan(1500);
  });

  // Unit test: fitSources keeps the input order and ids (a, b, c) even though sizes are sorted internally.
  // Why: evidence_source_ids and the UI rely on sources matching what the user selected.
  it("keeps the order and ids of the sources", () => {
    const xs = [src("a", 3000), src("b", 100), src("c", 3000)];
    expect(fitSources(xs, 2000).sources.map((s) => s.material_id)).toEqual(["a", "b", "c"]);
  });

  // Unit test: fitSources keeps 30 sources of growing size within MAX_SOURCE_CHARS in total without dropping any.
  // Why: property-style check that the prompt never exceeds the budget (cost and context-window limit).
  it("never goes over the budget, whatever the mix", () => {
    const xs = Array.from({ length: 30 }, (_, i) => src(String(i), 500 + i * 700));
    const out = fitSources(xs, MAX_SOURCE_CHARS);
    expect(total(out.sources)).toBeLessThanOrEqual(MAX_SOURCE_CHARS);
    expect(out.sources).toHaveLength(30);
  });

  // Unit test: fitSources returns no sources and no cuts for an empty list.
  // Why: drafts can be requested without any uploaded materials, so this must not crash.
  it("handles no sources", () => {
    expect(fitSources([])).toEqual({ sources: [], cut: [] });
  });
});
