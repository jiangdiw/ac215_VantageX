/**
 * Source library contract, shared by the browser, the Next.js route handlers and the Python
 * backend ({BACKEND_URL}/materials). Materials are chunked and embedded into the user's
 * personal index; drafts cite publishable chunks, internal ones never reach the model.
 */
import { z } from "zod";

export const Permission = z.enum(["publishable", "internal"]);
export type Permission = z.infer<typeof Permission>;

export const Material = z.object({
  material_id: z.string(),
  title: z.string(),
  permission: Permission,
  /** Original file name ("note.md" for pasted notes). */
  source: z.string(),
  /** Indexed passages (chunks). */
  chunks: z.number().int(),
  kind: z.enum(["pdf", "text"]).default("pdf"),
  pages: z.number().int().nullable().default(null),
  added_at: z.string().nullable().default(null),
});
export type Material = z.infer<typeof Material>;

export const MaterialList = z.object({
  /** demo = no ML API configured: nothing can be indexed. */
  mode: z.enum(["live", "demo"]),
  /** The shared demo account cannot add or change sources. */
  read_only: z.boolean(),
  materials: z.array(Material),
});
export type MaterialList = z.infer<typeof MaterialList>;

export const MaterialUpdate = z.object({ permission: Permission });

export const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;
export const ACCEPT = ".pdf,.txt,.md,application/pdf,text/plain,text/markdown";

/** The file types the backend can index (by extension, as browsers report types inconsistently). */
export function isSupportedFile(name: string): boolean {
  return /\.(pdf|txt|md)$/i.test(name);
}
