import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import { MaterialError } from "./material-error";
import { pdfToText } from "./pdf-text";

// The repository's sample PDF (two pages of synthetic lab notes).
const SAMPLE = path.resolve(__dirname, "../../../../data/sample/materials/sample_lab_notes.pdf");

/** Awaits a promise that must reject with a MaterialError, and returns that error for further checks. */
async function failure(promise: Promise<unknown>): Promise<MaterialError> {
  try {
    await promise;
  } catch (err) {
    expect(err).toBeInstanceOf(MaterialError);
    return err as MaterialError;
  }
  throw new Error("expected a MaterialError");
}

// pdfToText(): extracts text and page count from an uploaded PDF (uses the repo's sample PDF in data/sample).
// Unit tests.
describe("pdfToText", () => {
  // Unit test: pdfToText reads the 2-page sample PDF and returns pages=2, its title line and no NUL characters.
  // Why: end-to-end check of real PDF parsing plus cleanText (a NUL would break the Postgres insert).
  it("reads the text and the page count of a PDF", async () => {
    const out = await pdfToText(new Uint8Array(readFileSync(SAMPLE)));
    expect(out.pages).toBe(2);
    expect(out.text).toContain("Lab notes: LLM-as-judge reliability");
    expect(out.text).not.toContain("\u0000");
  });

  // Unit test: pdfToText rejects the bytes 'hello' (no %PDF- header) with status 415.
  // Why: magic-byte check - a .pdf name can be faked, so arbitrary files must not reach the parser.
  it("refuses a file that is not a PDF", async () => {
    expect((await failure(pdfToText(new TextEncoder().encode("hello")))).status).toBe(415);
  });

  // Unit test: pdfToText fails a file with a %PDF- header but garbage content with 422 and 'Could not read the PDF'.
  // Why: parser crashes must become a clear user-facing error, not a 500.
  it("refuses a broken PDF with a readable message", async () => {
    const broken = new TextEncoder().encode("%PDF-1.7\nthis is not a real document");
    const err = await failure(pdfToText(broken));
    expect(err.status).toBe(422);
    expect(err.message).toMatch(/Could not read the PDF/);
  });
});
