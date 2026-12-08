import { beforeEach, describe, expect, it, vi } from "vitest";

import { MaterialError } from "./material-error";

const unpdf = vi.hoisted(() => ({ getDocumentProxy: vi.fn(), extractText: vi.fn() }));
vi.mock("unpdf", () => unpdf);

const { MAX_PDF_PAGES, pdfToText } = await import("./pdf-text");

const HEADER = new TextEncoder().encode("%PDF-1.7\n");

/** Makes the faked PDF parser report `totalPages` pages containing `text`. */
function parsed(totalPages: number, text: string) {
  unpdf.getDocumentProxy.mockResolvedValue({ numPages: totalPages });
  unpdf.extractText.mockResolvedValue({ totalPages, text });
}

/** Awaits a promise that must fail with a MaterialError and returns that error. */
async function failure(promise: Promise<unknown>): Promise<MaterialError> {
  const err = await promise.then(
    () => null,
    (e: unknown) => e,
  );
  expect(err).toBeInstanceOf(MaterialError);
  return err as MaterialError;
}

beforeEach(() => vi.clearAllMocks());

// pdfToText(): the page limit and the empty-text check, with the PDF parser (unpdf) faked. Isolation tests.
describe("pdfToText limits", () => {
  // Isolation test: pdfToText refuses a PDF with more than MAX_PDF_PAGES pages with 413, before extracting any text.
  // Why: very long PDFs cost parse time and memory while only the first 100k characters are kept anyway, so the
  // check must happen on the page count, not after the expensive text extraction.
  it("refuses a PDF over the page limit without extracting its text", async () => {
    parsed(MAX_PDF_PAGES + 1, "Some text.");
    const err = await failure(pdfToText(HEADER));
    expect(err.status).toBe(413);
    expect(err.message).toContain(`${MAX_PDF_PAGES + 1} pages`);
    expect(unpdf.extractText).not.toHaveBeenCalled();
  });

  // Isolation test: pdfToText accepts a PDF with exactly MAX_PDF_PAGES pages and returns the cleaned text.
  // Why: the limit is inclusive; a 300-page paper must still upload.
  it("accepts a PDF at the page limit", async () => {
    parsed(MAX_PDF_PAGES, "Title  \r\nBody\u0000 text.");
    expect(await pdfToText(HEADER)).toEqual({ text: "Title\nBody text.", pages: MAX_PDF_PAGES });
  });

  // Isolation test: pdfToText answers 422 when the PDF has no extractable text (only whitespace and control chars).
  // Why: scanned PDFs without OCR would otherwise be stored as empty, useless sources.
  it("refuses a PDF without a text layer", async () => {
    parsed(3, "  \n\u0000\u0007 \n ");
    const err = await failure(pdfToText(HEADER));
    expect(err.status).toBe(422);
    expect(err.message).toMatch(/No extractable text/);
  });
});
