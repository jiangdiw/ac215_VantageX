/** Saved drafts: the drafts a user chose to keep and publish later. Shared by the browser and the server. */
import { z } from "zod";

export const SavedDraftInput = z.object({
  text: z.string().trim().min(1, "Nothing to save").max(4000),
  idea: z.string().trim().max(4000).default(""),
});

export type SavedDraft = { id: string; text: string; idea: string; createdAt: string };
