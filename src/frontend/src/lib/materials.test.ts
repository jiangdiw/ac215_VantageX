import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeDb, type FakeDb } from "@/test/fake-db";

import { MaterialError } from "./material-error";
import { MAX_SOURCE_CHARS, MAX_SOURCES_PER_USER } from "./materials-contract";

const getDb = vi.fn();
vi.mock("@/db", () => ({ getDb: () => getDb() }));

const { addMaterial, allSourceTexts, deleteMaterial, listMaterials, publishableTexts, updateMaterial } = await import("./materials");

const USER = "user-1";
const ID = "11111111-2222-4333-8444-555555555555";
const OTHER_ID = "66666666-7777-4888-9999-aaaaaaaaaaaa";

/** A `material` row as the list queries return it (every column except the text and the owner). */
function listRow(overrides: Record<string, unknown> = {}) {
  return {
    id: ID,
    title: "Lab notes",
    kind: "pdf",
    source: "notes.pdf",
    sourceUrl: null,
    permission: "publishable",
    chars: 1200,
    pages: 2,
    truncated: false,
    createdAt: new Date("2026-03-01T10:00:00Z"),
    ...overrides,
  };
}

/** Installs a fake database whose queries resolve, in order, to `results`. */
function useDb(...results: unknown[]): FakeDb {
  const fake = fakeDb(results);
  getDb.mockResolvedValue(fake.db);
  return fake;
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

beforeEach(() => getDb.mockReset());

// listMaterials(): the signed-in user's sources from the material table, newest first. Isolation tests (database faked).
describe("listMaterials", () => {
  // Isolation test: listMaterials maps stored rows to the Material contract and queries only the caller's rows.
  // Why: users must never see another user's sources, and odd stored values must still map to valid enum values.
  it("returns the owner's rows mapped to the API shape", async () => {
    const fake = useDb([listRow(), listRow({ id: OTHER_ID, kind: "weird", permission: "internal", sourceUrl: "https://x.org/a.pdf" })]);
    const out = await listMaterials(USER);

    expect(out[0]).toEqual({
      material_id: ID,
      title: "Lab notes",
      permission: "publishable",
      source: "notes.pdf",
      chars: 1200,
      kind: "pdf",
      pages: 2,
      url: null,
      truncated: false,
      added_at: "2026-03-01T10:00:00.000Z",
    });
    expect(out[1]).toMatchObject({ kind: "pdf", permission: "internal", url: "https://x.org/a.pdf" });
    const where = fake.whereSql(0);
    expect(where.sql).toContain('"user_id" = $1');
    expect(where.params).toEqual([USER]);
  });

  // Isolation test: listMaterials never selects the long text column for the list.
  // Why: lists load on every page view; sending up to 100k characters per source would be slow and leak nothing useful.
  it("does not select the source text", async () => {
    const fake = useDb([]);
    await listMaterials(USER);
    const columns = fake.args(0, "select")[0] as Record<string, unknown>;
    expect(Object.keys(columns)).not.toContain("content");
    expect(Object.keys(columns)).not.toContain("userId");
  });
});

// addMaterial(): stores a new source for a user, enforcing the per-user limit and the text length cap. Isolation tests.
describe("addMaterial", () => {
  const input = { title: "Notes", kind: "text" as const, source: "note.md", permission: "publishable" as const, text: "Hello." };

  // Isolation test: addMaterial refuses with 409 when the user already has the maximum number of sources.
  // Why: the 50-source limit bounds storage per account; no insert may happen past it.
  it("refuses a source over the per-user limit with 409", async () => {
    const fake = useDb([{ n: MAX_SOURCES_PER_USER }]);
    const err = await failure(addMaterial(USER, input));
    expect(err.status).toBe(409);
    expect(err.message).toContain(String(MAX_SOURCES_PER_USER));
    expect(fake.queries).toHaveLength(1);
    expect(fake.whereSql(0).params).toEqual([USER]);
  });

  // Isolation test: addMaterial inserts the row owned by the caller and returns it in the API shape.
  // Why: the owner id must come from the session, and optional fields must be stored as null, not undefined.
  it("inserts the source for the caller", async () => {
    const fake = useDb([{ n: MAX_SOURCES_PER_USER - 1 }], [listRow({ kind: "text", source: "note.md", pages: null, chars: 6 })]);
    const out = await addMaterial(USER, input);

    expect(fake.queries[1].calls[0].method).toBe("insert");
    expect(fake.args(1, "values")[0]).toEqual({
      userId: USER,
      title: "Notes",
      kind: "text",
      source: "note.md",
      sourceUrl: null,
      permission: "publishable",
      content: "Hello.",
      chars: 6,
      pages: null,
      truncated: false,
    });
    expect(out).toMatchObject({ material_id: ID, kind: "text", chars: 6 });
  });

  // Isolation test: addMaterial cuts text longer than MAX_SOURCE_CHARS and marks the row truncated.
  // Why: one source must never exceed the per-request text budget sent to the drafting model.
  it("cuts overlong text and records that it did", async () => {
    const fake = useDb([{ n: 0 }], [listRow()]);
    await addMaterial(USER, { ...input, text: "a".repeat(MAX_SOURCE_CHARS + 500), pages: 3, sourceUrl: "https://x.org/p.pdf" });
    const values = fake.args(1, "values")[0] as { content: string; chars: number; truncated: boolean; pages: number; sourceUrl: string };
    expect(values.content.length).toBeLessThanOrEqual(MAX_SOURCE_CHARS);
    expect(values.chars).toBe(values.content.length);
    expect(values.truncated).toBe(true);
    expect(values.pages).toBe(3);
    expect(values.sourceUrl).toBe("https://x.org/p.pdf");
  });
});

// updateMaterial() / deleteMaterial(): change or remove one source, only when the caller owns it. Isolation tests.
describe("updateMaterial and deleteMaterial", () => {
  // Isolation test: updateMaterial answers 404 for an id that is not a UUID without touching the database.
  // Why: malformed ids would otherwise reach Postgres and fail with a 500 (invalid uuid syntax).
  it("rejects a malformed id with 404 before querying", async () => {
    expect((await failure(updateMaterial(USER, "not-a-uuid", "internal"))).status).toBe(404);
    expect((await failure(deleteMaterial(USER, "../etc"))).status).toBe(404);
    expect(getDb).not.toHaveBeenCalled();
  });

  // Isolation test: updateMaterial scopes the update to the id and the caller, and answers 404 when no row matched.
  // Why: ownership rule - a user cannot change another user's source, and must not learn that it exists.
  it("updates only the caller's own source", async () => {
    const fake = useDb([]);
    expect((await failure(updateMaterial(USER, ID, "internal"))).status).toBe(404);
    expect(fake.args(0, "set")[0]).toEqual({ permission: "internal" });
    const where = fake.whereSql(0);
    expect(where.sql).toMatch(/"id" = \$1 and .*"user_id" = \$2/);
    expect(where.params).toEqual([ID, USER]);
  });

  // Isolation test: updateMaterial returns the updated source when the caller owns it.
  // Why: the library page replaces the row with the server's answer after a permission change.
  it("returns the updated source", async () => {
    useDb([listRow({ permission: "internal" })]);
    expect(await updateMaterial(USER, ID, "internal")).toMatchObject({ material_id: ID, permission: "internal" });
  });

  // Isolation test: deleteMaterial scopes the delete to the caller and answers 404 when nothing was deleted.
  // Why: ownership rule - deleting someone else's source must fail exactly like deleting a missing one.
  it("deletes only the caller's own source", async () => {
    const fake = useDb([], [{ id: ID }]);
    expect((await failure(deleteMaterial(USER, ID))).status).toBe(404);
    expect(fake.whereSql(0).params).toEqual([ID, USER]);
    await expect(deleteMaterial(USER, ID)).resolves.toBeUndefined();
  });
});

// publishableTexts(): the text of the sources a draft may use. Isolation tests (database faked).
describe("publishableTexts", () => {
  // Isolation test: publishableTexts with no ids asks for all of the caller's publishable sources, oldest first.
  // Why: internal sources must never reach the drafting model, and other users' sources never at all.
  it("returns only the caller's publishable sources", async () => {
    const fake = useDb([{ id: ID, title: "Lab notes", content: "Text." }]);
    const out = await publishableTexts(USER, []);

    expect(out).toEqual([{ material_id: ID, title: "Lab notes", text: "Text." }]);
    const where = fake.whereSql(0);
    expect(where.sql).toContain('"user_id" = $1');
    expect(where.sql).toContain('"permission" = $2');
    expect(where.sql).not.toContain(" in ");
    expect(where.params).toEqual([USER, "publishable"]);
  });

  // Isolation test: publishableTexts drops malformed ids and restricts the query to the remaining valid ones.
  // Why: client-supplied ids are untrusted; only well-formed ids may reach the IN (...) filter.
  it("filters to the requested valid ids", async () => {
    const fake = useDb([]);
    await publishableTexts(USER, [ID, "bogus", OTHER_ID]);
    const where = fake.whereSql(0);
    expect(where.sql).toContain(" in ");
    expect(where.params).toEqual([USER, "publishable", ID, OTHER_ID]);
  });

  // Isolation test: publishableTexts returns nothing, without a query, when every requested id is malformed.
  // Why: an empty filter must not silently widen to "all sources" when the user picked specific ones.
  it("returns nothing when no requested id is valid", async () => {
    expect(await publishableTexts(USER, ["bogus"])).toEqual([]);
    expect(getDb).not.toHaveBeenCalled();
  });
});

// allSourceTexts(): every source's text, for matching trends on the server. Isolation tests (database faked).
describe("allSourceTexts", () => {
  // Isolation test: allSourceTexts reads only the caller's sources, of both permissions, and maps them to id/title/text.
  // Why: trend matching runs on the server for this user only; another user's sources must never be read.
  it("returns all of the caller's sources and nobody else's", async () => {
    const fake = useDb([{ id: ID, title: "Lab notes", content: "Text." }]);
    expect(await allSourceTexts(USER)).toEqual([{ material_id: ID, title: "Lab notes", text: "Text." }]);
    const where = fake.whereSql(0);
    expect(where.sql).toContain('"user_id" = $1');
    expect(where.sql).not.toContain("permission");
    expect(where.params).toEqual([USER]);
  });
});
