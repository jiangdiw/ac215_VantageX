import { APIError } from "better-auth/api";
import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  verifySession: vi.fn(),
  saveProfile: vi.fn(),
  revalidatePath: vi.fn(),
  setPassword: vi.fn(),
  headers: vi.fn(async () => new Headers({ cookie: "s=1" })),
}));
vi.mock("@/lib/dal", () => ({ verifySession: mocks.verifySession }));
vi.mock("@/db", () => ({ getDb: vi.fn() }));
vi.mock("@/lib/profile-store", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/profile-store")>()),
  saveProfile: mocks.saveProfile,
}));
vi.mock("@/lib/auth", () => ({ getAuth: async () => ({ api: { setPassword: mocks.setPassword } }) }));
vi.mock("next/cache", () => ({ revalidatePath: mocks.revalidatePath }));
vi.mock("next/headers", () => ({ headers: mocks.headers }));

const { setPassword, updateProfile } = await import("./account");

const USER = { userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false };

/** FormData with the given string fields, as a form post delivers it to a Server Action. */
function form(fields: Record<string, string>): FormData {
  const data = new FormData();
  for (const [k, v] of Object.entries(fields)) data.append(k, v);
  return data;
}

beforeEach(() => {
  vi.clearAllMocks();
  mocks.verifySession.mockResolvedValue(USER);
});

// updateProfile Server Action: saves the Account page's profile form. Isolation tests (session and store faked).
describe("updateProfile", () => {
  // Isolation test: updateProfile refuses the demo account without saving.
  // Why: the shared demo workspace is read-only for everyone.
  it("refuses the demo account", async () => {
    mocks.verifySession.mockResolvedValue({ ...USER, isDemo: true });
    expect(await updateProfile(undefined, form({ displayName: "X", niche: "other" }))).toEqual({
      error: "The demo workspace is shared and read-only.",
    });
    expect(mocks.saveProfile).not.toHaveBeenCalled();
  });

  // Isolation test: updateProfile returns the first validation message for invalid input and saves nothing.
  // Why: the form shows this message inline; invalid data must never be stored.
  it("returns the validation message", async () => {
    const out = await updateProfile(undefined, form({ displayName: "Ada", xHandle: "bad handle!", niche: "other" }));
    expect(out).toEqual({ error: "Use 1-15 letters, numbers or underscores" });
    expect(mocks.saveProfile).not.toHaveBeenCalled();
  });

  // Isolation test: updateProfile saves the normalized profile for the session user and revalidates the layout.
  // Why: the owner comes from the session; missing optional fields default to empty strings.
  it("saves the profile for the session user", async () => {
    expect(await updateProfile(undefined, form({ displayName: " Ada ", xHandle: "@ada", niche: "product" }))).toEqual({ ok: true });
    expect(mocks.saveProfile).toHaveBeenCalledWith("u1", { displayName: "Ada", xHandle: "ada", niche: "product", topics: "" });
    expect(mocks.revalidatePath).toHaveBeenCalledWith("/", "layout");
  });
});

// setPassword Server Action: adds email + password sign-in to a Google-only account. Isolation tests (session and Better Auth faked).
describe("setPassword", () => {
  // Isolation test: setPassword refuses the demo account without calling Better Auth.
  // Why: nobody may change the shared demo account's credentials.
  it("refuses the demo account", async () => {
    mocks.verifySession.mockResolvedValue({ ...USER, isDemo: true });
    expect(await setPassword(undefined, form({ password: "long-enough-pw", confirm: "long-enough-pw" }))).toEqual({
      error: "The demo workspace is read-only.",
    });
    expect(mocks.setPassword).not.toHaveBeenCalled();
  });

  // Isolation test: setPassword rejects a short password and a mismatched confirmation.
  // Why: password policy (at least 10 characters) is enforced server-side, not only in the browser.
  it("validates the new password", async () => {
    expect(await setPassword(undefined, form({ password: "short", confirm: "short" }))).toEqual({ error: "Use at least 10 characters" });
    expect(await setPassword(undefined, form({ password: "long-enough-pw", confirm: "different-pw" }))).toEqual({
      error: "Passwords do not match",
    });
    expect(mocks.setPassword).not.toHaveBeenCalled();
  });

  // Isolation test: setPassword calls Better Auth with the request headers and revalidates /account.
  // Why: the session cookie in the headers decides whose account gets the password.
  it("sets the password through Better Auth", async () => {
    mocks.setPassword.mockResolvedValue({ status: true });
    expect(await setPassword(undefined, form({ password: "long-enough-pw", confirm: "long-enough-pw" }))).toEqual({ ok: true });
    const call = mocks.setPassword.mock.calls[0][0] as { body: unknown; headers: Headers };
    expect(call.body).toEqual({ newPassword: "long-enough-pw" });
    expect(call.headers.get("cookie")).toBe("s=1");
    expect(mocks.revalidatePath).toHaveBeenCalledWith("/account");
  });

  // Isolation test: setPassword returns a Better Auth APIError's message and rethrows other errors.
  // Why: expected failures (e.g. password already set) show in the form; unexpected ones must not be swallowed.
  it("maps Better Auth errors", async () => {
    mocks.setPassword.mockRejectedValueOnce(new APIError("BAD_REQUEST", { message: "user already has a password" }));
    expect(await setPassword(undefined, form({ password: "long-enough-pw", confirm: "long-enough-pw" }))).toEqual({
      error: "user already has a password",
    });
    mocks.setPassword.mockRejectedValueOnce(new Error("db down"));
    await expect(setPassword(undefined, form({ password: "long-enough-pw", confirm: "long-enough-pw" }))).rejects.toThrow("db down");
  });
});
