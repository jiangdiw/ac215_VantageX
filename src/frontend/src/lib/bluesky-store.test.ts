import { beforeEach, describe, expect, it, vi } from "vitest";

import { fakeDb } from "@/test/fake-db";

const mocks = vi.hoisted(() => ({ getDb: vi.fn() }));
vi.mock("@/db", () => ({ getDb: mocks.getDb }));

const store = await import("./bluesky-store");
const { encryptSecret } = await import("./credential-crypto");

const PASSWORD = "abcd-efgh-ijkl-mnop";

beforeEach(() => {
  vi.clearAllMocks();
  process.env.BLUESKY_CREDENTIAL_KEY = Buffer.alloc(32, 5).toString("base64");
});

describe("Bluesky connection store", () => {
  // Isolation test: saving a connection writes the app password only in encrypted form.
  // Why: a database leak must not reveal anyone's Bluesky app password.
  it("stores the app password encrypted", async () => {
    const fake = fakeDb([[]]);
    mocks.getDb.mockResolvedValue(fake.db);
    await store.saveBlueskyAccount("u1", { handle: "ada.bsky.social", did: "did:plc:abc", appPassword: PASSWORD });
    const values = fake.args(0, "values")[0] as Record<string, unknown>;
    expect(values).toMatchObject({ userId: "u1", handle: "ada.bsky.social", did: "did:plc:abc" });
    expect(JSON.stringify(values)).not.toContain(PASSWORD);
    expect(String(values.appPasswordEnc)).toMatch(/^v1\./);
  });

  // Isolation test: publishing reads the password back decrypted; the status shown to the browser has no secret.
  // Why: only the publish step may use the password; the account page must only ever see the handle.
  // Unit test: countPublishedPosts returns the number of the user's published posts as a number.
  // Why: the studio shows this count as progress; the database returns it as a string.
  it("counts the user's published posts", async () => {
    const fake = fakeDb([[{ n: "3" }]]);
    mocks.getDb.mockResolvedValue(fake.db);
    expect(await store.countPublishedPosts("u1")).toBe(3);
  });

  // Isolation test: publishing reads the password back decrypted; the status shown to the browser has no secret.
  // Why: only the publish step may use the password; the account page must only ever see the handle.
  it("decrypts only for publishing and never exposes it in the status", async () => {
    const enc = encryptSecret(PASSWORD);
    const fake = fakeDb([[{ handle: "ada.bsky.social", did: "did:plc:abc", appPasswordEnc: enc }], [{ handle: "ada.bsky.social" }]]);
    mocks.getDb.mockResolvedValue(fake.db);
    expect(await store.getBlueskyCredentials("u1")).toEqual({ handle: "ada.bsky.social", did: "did:plc:abc", appPassword: PASSWORD });
    expect(await store.getBlueskyStatus("u1")).toEqual({ connected: true, handle: "ada.bsky.social" });
  });
});
