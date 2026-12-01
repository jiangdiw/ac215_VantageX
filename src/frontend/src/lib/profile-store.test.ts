import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeDb, type FakeDb } from "@/test/fake-db";

const getDb = vi.fn();
vi.mock("@/db", () => ({ getDb: () => getDb() }));

const { ProfileInput, getProfile, saveProfile } = await import("./profile-store");

const USER = "user-1";

/** Installs a fake database whose queries resolve, in order, to `results`. */
function useDb(...results: unknown[]): FakeDb {
  const fake = fakeDb(results);
  getDb.mockResolvedValue(fake.db);
  return fake;
}

beforeEach(() => getDb.mockReset());

// ProfileInput: validation of the Account page's profile form. Unit tests.
describe("ProfileInput", () => {
  // Unit test: ProfileInput trims fields and strips a leading @ from the X handle.
  // Why: users paste "@handle"; the stored value must be the bare handle.
  it("normalizes the handle", () => {
    const out = ProfileInput.parse({ displayName: "  Ada ", xHandle: " @ada_l ", niche: "product", topics: " evals " });
    expect(out).toEqual({ displayName: "Ada", xHandle: "ada_l", niche: "product", topics: "evals" });
  });

  // Unit test: ProfileInput rejects an empty name, an invalid handle and an unknown niche.
  // Why: server-side validation; the form posts raw strings that may be tampered with.
  it("rejects invalid input", () => {
    const ok = { displayName: "Ada", xHandle: "", niche: "other", topics: "" };
    expect(ProfileInput.safeParse(ok).success).toBe(true);
    expect(ProfileInput.safeParse({ ...ok, displayName: "  " }).success).toBe(false);
    expect(ProfileInput.safeParse({ ...ok, xHandle: "has space" }).success).toBe(false);
    expect(ProfileInput.safeParse({ ...ok, xHandle: "a".repeat(16) }).success).toBe(false);
    expect(ProfileInput.safeParse({ ...ok, niche: "crypto" }).success).toBe(false);
  });
});

// getProfile() / saveProfile(): the profile row in Postgres. Isolation tests (database faked).
describe("profile store", () => {
  // Isolation test: getProfile returns defaults built from the account name when the user has no profile row.
  // Why: new users must see a usable profile form before saving anything.
  it("returns defaults for a user without a profile", async () => {
    const fake = useDb([]);
    expect(await getProfile(USER, "Ada")).toEqual({ displayName: "Ada", xHandle: "", niche: "ai_ml_research", topics: "", updatedAt: null });
    expect(fake.whereSql(0).params).toEqual([USER]);
  });

  // Isolation test: getProfile maps a stored row and turns an unknown stored niche into "other".
  // Why: a niche value removed from the list must not break the form's select.
  it("maps a stored profile", async () => {
    useDb([{ userId: USER, displayName: "Ada L", xHandle: "ada", niche: "retired_value", topics: "evals", updatedAt: new Date("2026-05-01T00:00:00Z") }]);
    expect(await getProfile(USER, "Ada")).toEqual({
      displayName: "Ada L",
      xHandle: "ada",
      niche: "other",
      topics: "evals",
      updatedAt: "2026-05-01T00:00:00.000Z",
    });
  });

  // Isolation test: saveProfile upserts the caller's row keyed by user id and bumps updatedAt on conflict.
  // Why: saving twice must update the one profile, never create a second row or write another user's.
  it("upserts the profile for the caller", async () => {
    const fake = useDb(undefined);
    const input = { displayName: "Ada", xHandle: "ada", niche: "product" as const, topics: "" };
    await saveProfile(USER, input);

    expect(fake.args(0, "values")[0]).toEqual({ userId: USER, ...input });
    const upsert = fake.args(0, "onConflictDoUpdate")[0] as { set: Record<string, unknown> };
    expect(upsert.set).toMatchObject(input);
    expect(upsert.set.updatedAt).toBeInstanceOf(Date);
  });
});
