import { describe, expect, it } from "vitest";

import { cleanText, fitSources, limitText, titleFromName, type SourceText } from "./material-text";
import { ACCEPT, MAX_SOURCE_CHARS, isSupportedFile } from "./materials-contract";

describe("cleanText", () => {
  it("unifies line breaks and trims", () => {
    expect(cleanText("  a\r\nb\rc  ")).toBe("a\nb\nc");
  });

  it("drops NUL and other control characters but keeps tabs and line breaks", () => {
    expect(cleanText("a\u0000b\u0007c\td\ne")).toBe("abc\td\ne");
  });

  it("removes trailing spaces and collapses blank lines", () => {
    expect(cleanText("one  \n\n\n\n\ntwo \t\n")).toBe("one\n\ntwo");
  });

  it("returns an empty string for blank text", () => {
    expect(cleanText(" \n\t \u0000 ")).toBe("");
  });
});

describe("limitText", () => {
  it("leaves short text alone", () => {
    expect(limitText("short", 100)).toEqual({ text: "short", truncated: false });
    expect(limitText("x".repeat(100), 100).truncated).toBe(false);
  });

  it("cuts at the limit and says so", () => {
    const out = limitText("x".repeat(250), 100);
    expect(out.truncated).toBe(true);
    expect(out.text).toHaveLength(100);
  });

  it("prefers the end of a paragraph or sentence near the limit", () => {
    const text = `${"a".repeat(94)}. Next sentence that is cut off here and more words after`;
    const out = limitText(text, 100);
    expect(out.truncated).toBe(true);
    expect(out.text.endsWith("a.")).toBe(true);
  });

  it("uses the per-source limit by default", () => {
    expect(limitText("x".repeat(MAX_SOURCE_CHARS + 1)).text).toHaveLength(MAX_SOURCE_CHARS);
    expect(MAX_SOURCE_CHARS).toBe(100_000);
  });
});

describe("titleFromName", () => {
  it("drops the .pdf extension and trims", () => {
    expect(titleFromName("2401.01234.pdf")).toBe("2401.01234");
    expect(titleFromName("My Paper.PDF")).toBe("My Paper");
    expect(titleFromName("  .pdf")).toBe("Untitled");
  });
});

describe("upload types", () => {
  it("accepts PDF files only", () => {
    expect(isSupportedFile("paper.pdf")).toBe(true);
    expect(isSupportedFile("PAPER.PDF")).toBe(true);
    for (const name of ["notes.txt", "notes.md", "paper.pdf.exe", "pdf"]) expect(isSupportedFile(name)).toBe(false);
    expect(ACCEPT).not.toMatch(/txt|md/);
  });
});

describe("fitSources", () => {
  const src = (id: string, n: number): SourceText => ({ material_id: id, title: `T${id}`, text: "word ".repeat(n / 5).trim() });
  const total = (xs: SourceText[]) => xs.reduce((n, s) => n + s.text.length, 0);

  it("passes everything through when it fits", () => {
    const xs = [src("a", 500), src("b", 500)];
    expect(fitSources(xs, 1000)).toEqual({ sources: xs, cut: [] });
  });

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

  it("keeps the order and ids of the sources", () => {
    const xs = [src("a", 3000), src("b", 100), src("c", 3000)];
    expect(fitSources(xs, 2000).sources.map((s) => s.material_id)).toEqual(["a", "b", "c"]);
  });

  it("never goes over the budget, whatever the mix", () => {
    const xs = Array.from({ length: 30 }, (_, i) => src(String(i), 500 + i * 700));
    const out = fitSources(xs, MAX_SOURCE_CHARS);
    expect(total(out.sources)).toBeLessThanOrEqual(MAX_SOURCE_CHARS);
    expect(out.sources).toHaveLength(30);
  });

  it("handles no sources", () => {
    expect(fitSources([])).toEqual({ sources: [], cut: [] });
  });
});
