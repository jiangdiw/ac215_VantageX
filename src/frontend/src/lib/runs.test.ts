import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeDb, type FakeDb } from "@/test/fake-db";

const getDb = vi.fn();
vi.mock("@/db", () => ({ getDb: () => getDb() }));

const { getDraftRun, listDraftRuns, usageStats } = await import("./runs");

const USER = "user-1";
const RUN_ID = "0f0e0d0c-0b0a-4908-8706-050403020100";

/** Installs a fake database whose queries resolve, in order, to `results`. */
function useDb(...results: unknown[]): FakeDb {
  const fake = fakeDb(results);
  getDb.mockResolvedValue(fake.db);
  return fake;
}

/** A stored draft_run row with one valid draft; `overrides` replace columns. */
function runRow(overrides: Record<string, unknown> = {}) {
  return {
    id: RUN_ID,
    userId: USER,
    idea: "LLM judges disagree with humans",
    mode: "live",
    model: "claude-test",
    dataVersion: "v7",
    request: { idea: "LLM judges disagree with humans", context_k: 8 },
    drafts: [
      { id: "d1", text: "A post.", rationale: "Like @someauthor did, lead with a number.", evidence_post_ids: ["p1"], score: 0.4 },
    ],
    createdAt: new Date("2026-04-02T08:30:00Z"),
    ...overrides,
  };
}

beforeEach(() => getDb.mockReset());

// listDraftRuns(): the user's recent draft runs for the history list. Isolation tests (database faked).
describe("listDraftRuns", () => {
  // Isolation test: listDraftRuns returns the caller's runs with ISO dates and numeric draft counts, 8 by default.
  // Why: Postgres returns jsonb_array_length as a string and dates as Date objects; the JSON API needs numbers and strings.
  it("maps the caller's runs and applies the default limit", async () => {
    const fake = useDb([{ id: RUN_ID, idea: "Idea", createdAt: new Date("2026-04-02T08:30:00Z"), model: null, mode: "demo", drafts: "3" }]);
    const out = await listDraftRuns(USER);

    expect(out).toEqual([{ id: RUN_ID, idea: "Idea", createdAt: "2026-04-02T08:30:00.000Z", model: null, mode: "demo", drafts: 3 }]);
    expect(fake.args(0, "limit")).toEqual([8]);
    expect(fake.whereSql(0).params).toEqual([USER]);
  });
});

// getDraftRun(): one stored run with its drafts, for the history detail page. Isolation tests (database faked).
describe("getDraftRun", () => {
  // Isolation test: getDraftRun returns null for an id that is not UUID-shaped, without querying.
  // Why: the id comes from the URL; malformed ids must give a 404, not a database error.
  it("returns null for a malformed id", async () => {
    expect(await getDraftRun(USER, "nope")).toBeNull();
    expect(getDb).not.toHaveBeenCalled();
  });

  // Isolation test: getDraftRun scopes the lookup to the caller and returns null when no row matches.
  // Why: ownership rule - one user's draft history must not be readable by another user.
  it("returns null for a run the caller does not own", async () => {
    const fake = useDb([]);
    expect(await getDraftRun(USER, RUN_ID)).toBeNull();
    const where = fake.whereSql(0);
    expect(where.sql).toMatch(/"id" = \$1 and .*"user_id" = \$2/);
    expect(where.params).toEqual([RUN_ID, USER]);
  });

  // Isolation test: getDraftRun maps a stored run, reads context_k from the request and masks @mentions in rationales.
  // Why: runs stored before anonymization may name peer authors; the history page must not reveal them.
  it("returns the run with anonymized rationales", async () => {
    useDb([runRow()]);
    const run = await getDraftRun(USER, RUN_ID);

    expect(run).toMatchObject({ id: RUN_ID, createdAt: "2026-04-02T08:30:00.000Z", dataVersion: "v7", contextK: 8, drafts: 1 });
    expect(run?.items[0].rationale).toBe("Like @s***r did, lead with a number.");
    expect(run?.items[0].evidence_source_ids).toEqual([]);
  });

  // Isolation test: getDraftRun survives a row with malformed drafts JSON and no request, using safe defaults.
  // Why: old or hand-edited rows must not crash the history page.
  it("falls back to defaults for malformed stored data", async () => {
    useDb([runRow({ drafts: [{ nope: true }], request: null })]);
    expect(await getDraftRun(USER, RUN_ID)).toMatchObject({ contextK: 5, drafts: 0, items: [] });
  });
});

// usageStats(): counts for the overview dashboard. Isolation tests (database faked).
describe("usageStats", () => {
  // Isolation test: usageStats converts the aggregate strings Postgres returns into numbers, per user.
  // Why: count/avg/sum come back as strings from node-postgres; the dashboard must show numbers.
  it("converts aggregates to numbers", async () => {
    const fake = useDb([{ n: "4", knn: "0.25" }], [{ n: "2", drafts: "6" }]);
    expect(await usageStats(USER)).toEqual({ ideasChecked: 4, draftRuns: 2, draftsWritten: 6, avgKnn: 0.25 });
    expect(fake.whereSql(0).params).toEqual([USER]);
    expect(fake.whereSql(1).params).toEqual([USER]);
  });

  // Isolation test: usageStats reports zeros and a null average for a user with no runs.
  // Why: a new account's dashboard must render "no data" instead of NaN.
  it("handles a user with no runs", async () => {
    useDb([{ n: 0, knn: null }], []);
    expect(await usageStats(USER)).toEqual({ ideasChecked: 0, draftRuns: 0, draftsWritten: 0, avgKnn: null });
  });
});
