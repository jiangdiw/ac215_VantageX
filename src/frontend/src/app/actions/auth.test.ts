import { APIError } from "better-auth/api";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  signInEmail: vi.fn(),
  signOut: vi.fn(),
  headers: vi.fn(async () => new Headers()),
  redirect: vi.fn((to: string) => {
    throw new Error(`redirect:${to}`);
  }),
}));
vi.mock("@/lib/auth", () => ({
  DEMO_EMAIL: "demo@example.test",
  getAuth: async () => ({ api: { signInEmail: mocks.signInEmail, signOut: mocks.signOut } }),
}));
vi.mock("next/headers", () => ({ headers: mocks.headers }));
vi.mock("next/navigation", () => ({ redirect: mocks.redirect }));

const { signInDemo, signOut } = await import("./auth");

/** FormData carrying the post-login target `next`, as the sign-in form sends it. */
function withNext(next?: string): FormData {
  const data = new FormData();
  if (next !== undefined) data.append("next", next);
  return data;
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllEnvs());

// signInDemo / signOut Server Actions. Isolation tests (Better Auth, headers and redirect faked).
describe("auth actions", () => {
  // Isolation test: signInDemo reports that the demo is not configured when DEMO_USER_PASSWORD is unset.
  // Why: deployments without the demo seed must show a clear message instead of failing.
  it("explains a missing demo configuration", async () => {
    vi.stubEnv("DEMO_USER_PASSWORD", "");
    expect(await signInDemo(undefined, withNext())).toEqual({ error: "The demo workspace is not configured on this deployment." });
    expect(mocks.signInEmail).not.toHaveBeenCalled();
  });

  // Isolation test: signInDemo signs in with the demo email and the server-side password, then redirects to `next`.
  // Why: the demo password lives only in server env vars; the browser never sees it.
  it("signs into the demo account and redirects", async () => {
    vi.stubEnv("DEMO_USER_PASSWORD", "demo-pw-test");
    await expect(signInDemo(undefined, withNext("/library?tab=1"))).rejects.toThrow("redirect:/library?tab=1");
    expect(mocks.signInEmail.mock.calls[0][0]).toMatchObject({ body: { email: "demo@example.test", password: "demo-pw-test" } });
  });

  // Isolation test: signInDemo only follows same-site relative `next` paths and falls back to /overview otherwise.
  // Why: open-redirect protection - a crafted sign-in link must not send users to another site.
  // Includes "/\\evil.example" and tab/newline tricks, which browsers turn into "//evil.example" (an outside site).
  it.each([["https://evil.example"], ["//evil.example/x"], ["/\\evil.example"], ["/\\/evil.example"], ["/\t/evil.example"],
    ["/\n/evil.example"], ["overview"], [""]])("ignores next=%j", async (next) => {
    vi.stubEnv("DEMO_USER_PASSWORD", "demo-pw-test");
    await expect(signInDemo(undefined, withNext(next))).rejects.toThrow("redirect:/overview");
  });

  // Isolation test: signInDemo turns a Better Auth APIError into a readable message and rethrows other errors.
  // Why: a missing demo user (seed not run) is an expected setup problem; real failures must still surface.
  it("maps Better Auth errors", async () => {
    vi.stubEnv("DEMO_USER_PASSWORD", "demo-pw-test");
    mocks.signInEmail.mockRejectedValueOnce(new APIError("UNAUTHORIZED", { message: "Invalid email or password" }));
    expect(await signInDemo(undefined, withNext())).toEqual({ error: "The demo workspace is unavailable. Run the demo seed script." });
    mocks.signInEmail.mockRejectedValueOnce(new Error("db down"));
    await expect(signInDemo(undefined, withNext())).rejects.toThrow("db down");
  });

  // Isolation test: signOut ends the Better Auth session for the request and redirects to /signin.
  // Why: signing out must clear the server session, not only navigate away.
  it("signs out and redirects to sign-in", async () => {
    await expect(signOut()).rejects.toThrow("redirect:/signin");
    expect(mocks.signOut).toHaveBeenCalledTimes(1);
  });
});
