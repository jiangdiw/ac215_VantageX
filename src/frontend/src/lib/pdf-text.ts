import "server-only";

import { extractText, getDocumentProxy } from "unpdf";

import { cleanText } from "./material-text";
import { MaterialError } from "./material-error";

/** PDFs longer than this are refused: only the first MAX_SOURCE_CHARS characters are kept anyway. */
export const MAX_PDF_PAGES = 300;

/** The text of a PDF (all pages, joined) and its page count. Scanned PDFs without a text layer have no text. */
export async function pdfToText(bytes: Uint8Array): Promise<{ text: string; pages: number }> {
  if (Buffer.from(bytes.subarray(0, 5)).toString("latin1") !== "%PDF-") {
    throw new MaterialError(415, "That file is not a PDF.");
  }
  let pages: number;
  let text: string;
  try {
    const pdf = await getDocumentProxy(new Uint8Array(bytes));
    const out = await extractText(pdf, { mergePages: true });
    pages = out.totalPages;
    text = out.text;
  } catch (err) {
    throw new MaterialError(422, `Could not read the PDF: ${(err as Error).message}`);
  }
  if (pages > MAX_PDF_PAGES) throw new MaterialError(413, `That PDF has ${pages} pages; the limit is ${MAX_PDF_PAGES}.`);
  const clean = cleanText(text);
  if (!clean) throw new MaterialError(422, "No extractable text (scanned PDFs need OCR).");
  return { text: clean, pages };
}
