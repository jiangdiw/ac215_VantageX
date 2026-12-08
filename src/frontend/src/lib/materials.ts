import "server-only";

import { and, count, desc, eq, inArray } from "drizzle-orm";
import { z } from "zod";

import { getDb } from "@/db";
import { material } from "@/db/schema";

import { MaterialError } from "./material-error";
import { limitText, type SourceText } from "./material-text";
import { MAX_SOURCES_PER_USER, Material, type Permission } from "./materials-contract";

export { MaterialError };

type Row = typeof material.$inferSelect;
const Id = z.uuid();

function toMaterial(row: Omit<Row, "content" | "userId">): Material {
  return {
    material_id: row.id,
    title: row.title,
    permission: row.permission === "internal" ? "internal" : "publishable",
    source: row.source,
    chars: row.chars,
    kind: row.kind === "text" ? "text" : "pdf",
    pages: row.pages,
    url: row.sourceUrl,
    truncated: row.truncated,
    added_at: row.createdAt.toISOString(),
  };
}

/** Columns for lists: everything except the (long) text. */
const LIST_COLUMNS = {
  id: material.id,
  title: material.title,
  kind: material.kind,
  source: material.source,
  sourceUrl: material.sourceUrl,
  permission: material.permission,
  chars: material.chars,
  pages: material.pages,
  truncated: material.truncated,
  createdAt: material.createdAt,
};

export async function listMaterials(userId: string): Promise<Material[]> {
  const db = await getDb();
  const rows = await db
    .select(LIST_COLUMNS)
    .from(material)
    .where(eq(material.userId, userId))
    .orderBy(desc(material.createdAt));
  return rows.map(toMaterial);
}

export type NewMaterial = {
  title: string;
  kind: "text" | "pdf";
  source: string;
  sourceUrl?: string | null;
  permission: Permission;
  /** Cleaned text; cut at the per-source limit here. */
  text: string;
  pages?: number | null;
};

export async function addMaterial(userId: string, input: NewMaterial): Promise<Material> {
  const db = await getDb();
  const [{ n }] = await db.select({ n: count() }).from(material).where(eq(material.userId, userId));
  if (n >= MAX_SOURCES_PER_USER) {
    throw new MaterialError(409, `You can keep up to ${MAX_SOURCES_PER_USER} sources. Delete one to add another.`);
  }
  const { text, truncated } = limitText(input.text);
  const [row] = await db
    .insert(material)
    .values({
      userId,
      title: input.title,
      kind: input.kind,
      source: input.source,
      sourceUrl: input.sourceUrl ?? null,
      permission: input.permission,
      content: text,
      chars: text.length,
      pages: input.pages ?? null,
      truncated,
    })
    .returning(LIST_COLUMNS);
  return toMaterial(row);
}

export async function updateMaterial(userId: string, id: string, permission: Permission): Promise<Material> {
  if (!Id.safeParse(id).success) throw new MaterialError(404, "Source not found");
  const db = await getDb();
  const [row] = await db
    .update(material)
    .set({ permission })
    .where(and(eq(material.id, id), eq(material.userId, userId)))
    .returning(LIST_COLUMNS);
  if (!row) throw new MaterialError(404, "Source not found");
  return toMaterial(row);
}

export async function deleteMaterial(userId: string, id: string): Promise<void> {
  if (!Id.safeParse(id).success) throw new MaterialError(404, "Source not found");
  const db = await getDb();
  const rows = await db
    .delete(material)
    .where(and(eq(material.id, id), eq(material.userId, userId)))
    .returning({ id: material.id });
  if (rows.length === 0) throw new MaterialError(404, "Source not found");
}


/**
 * The text of the user's publishable sources, for drafting. With no ids, all publishable sources; with ids,
 * only those (internal sources and other users' sources are never returned). Oldest first, so the order is stable.
 */
export async function publishableTexts(userId: string, ids: string[]): Promise<SourceText[]> {
  const wanted = ids.filter((id) => Id.safeParse(id).success);
  if (ids.length > 0 && wanted.length === 0) return [];
  const db = await getDb();
  const rows = await db
    .select({ id: material.id, title: material.title, content: material.content })
    .from(material)
    .where(
      and(
        eq(material.userId, userId),
        eq(material.permission, "publishable"),
        wanted.length > 0 ? inArray(material.id, wanted) : undefined,
      ),
    )
    .orderBy(material.createdAt);
  return rows.map((r) => ({ material_id: r.id, title: r.title, text: r.content }));
}

/**
 * Title and text of every source the user has (publishable and internal), oldest first. Only for matching on the
 * server (e.g. which trends appear in the user's sources); the text itself must not be sent anywhere.
 */
export async function allSourceTexts(userId: string): Promise<Array<{ material_id: string; title: string; text: string }>> {
  const db = await getDb();
  const rows = await db
    .select({ id: material.id, title: material.title, content: material.content })
    .from(material)
    .where(eq(material.userId, userId))
    .orderBy(material.createdAt);
  return rows.map((r) => ({ material_id: r.id, title: r.title, text: r.content }));
}
