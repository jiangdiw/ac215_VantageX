import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { MaterialError } from "./material-error";
import { pdfToText } from "./pdf-text";

// The repository's sample PDF (two pages of synthetic lab notes).
const SAMPLE = path.resolve(__dirname, "../../../../data/sample/materials/sample_lab_notes.pdf");

async function failure(promise: Promise<unknown>): Promise<MaterialError> {
  try {
    await promise;
  } catch (err) {
    expect(err).toBeInstanceOf(MaterialError);
    return err as MaterialError;
  }
  throw new Error("expected a MaterialError");
}

describe("pdfToText", () => {
  it("reads the text and the page count of a PDF", async () => {
    const out = await pdfToText(new Uint8Array(readFileSync(SAMPLE)));
    expect(out.pages).toBe(2);
    expect(out.text).toContain("Lab notes: LLM-as-judge reliability");
    expect(out.text).not.toContain("\u0000");
  });

  it("refuses a file that is not a PDF", async () => {
    expect((await failure(pdfToText(new TextEncoder().encode("hello")))).status).toBe(415);
  });

  it("refuses a broken PDF with a readable message", async () => {
    const broken = new TextEncoder().encode("%PDF-1.7\nthis is not a real document");
    const err = await failure(pdfToText(broken));
    expect(err.status).toBe(422);
    expect(err.message).toMatch(/Could not read the PDF/);
  });
});
