/**
 * Source library contract, shared by the browser and the Next.js route handlers.
 * Sources are stored in the web app's database (table `material`) as text: a pasted note, or the text
 * extracted from a PDF (the file itself is not kept). Drafts give Claude the text of the sources the
 * user picks; internal sources never reach the model.
 */
import { z } from "zod";

export const Permission = z.enum(["publishable", "internal"]);
export type Permission = z.infer<typeof Permission>;

export const Material = z.object({
  material_id: z.string(),
  title: z.string(),
  permission: Permission,
  /** "note.md" for pasted notes, otherwise the PDF's file name. */
  source: z.string(),
  /** Characters of text stored (at most MAX_SOURCE_CHARS). */
  chars: z.number().int(),
  kind: z.enum(["pdf", "text"]).default("pdf"),
  pages: z.number().int().nullable().default(null),
  /** The link a PDF was fetched from ("Paste a link"). */
  url: z.string().nullable().default(null),
  /** The text was longer than MAX_SOURCE_CHARS and was cut when saved. */
  truncated: z.boolean().default(false),
  added_at: z.string().nullable().default(null),
});
export type Material = z.infer<typeof Material>;

export const MaterialList = z.object({
  /** The shared demo account cannot add or change sources. */
  read_only: z.boolean(),
  materials: z.array(Material),
});
export type MaterialList = z.infer<typeof MaterialList>;

export const MaterialUpdate = z.object({ permission: Permission });

export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
/** Longest text kept per source (and the most a single draft request sends in total). */
export const MAX_SOURCE_CHARS = 100_000;
/** Most sources one user can keep. */
export const MAX_SOURCES_PER_USER = 50;
export const ACCEPT = ".pdf,application/pdf";

/** Upload accepts PDF files only (by extension, as browsers report types inconsistently). */
export function isSupportedFile(name: string): boolean {
  return /\.pdf$/i.test(name);
}
