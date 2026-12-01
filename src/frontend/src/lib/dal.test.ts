import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({
  headers: vi.fn(),
  getSession: vi.fn(),
  getProfile: vi.fn(),
  redirect: vi.fn((to: string) => {
    throw new Error(`redirect:${to}`);
  }),
}));

vi.mock("next/headers", () => ({ headers: mocks.headers }));
vi.mock("next/navigation", () => ({ redirect: mocks.redirect }));
// React's request cache only exists in the server runtime; here each call runs the function.
vi.mock("react", async (importOriginal) => ({ ...(await importOriginal<object>()), cache: <T>(fn: T) => fn }));
vi.mock("./auth", () => ({
  DEMO_EMAIL: "demo@example.test",
  getAuth: async () => ({ api: { getSession: mocks.getSession } }),
}));
vi.mock("./profile-store", () => ({ getProfile: mocks.getProfile }));

const { getCurrentUser, readSession, verifySession } = await import("./dal");

const REQUEST_HEADERS = new Headers({ cookie: "session=abc" });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.headers.mockResolvedValue(REQUEST_HEADERS);
});

// Data Access Layer (dal.ts): readSession / verifySession / getCurrentUser. Isolation tests (Better Auth and request faked).
describe("data access layer", () => {
  // Isolation test: readSession returns null when Better Auth finds no session for the request headers.
  // Why: route handlers rely on null to answer 401 for anonymous callers.
  it("returns null without a session", async () => {
    mocks.getSession.mockResolvedValue(null);
    expect(await readSession()).toBeNull();
    expect(mocks.getSession).toHaveBeenCalledWith({ headers: REQUEST_HEADERS });
  });

  // Isolation test: readSession maps the session user and flags only the demo email as the demo account.
  // Why: the demo flag drives every read-only (403) check, so it must be exact.
  it("maps the session user and the demo flag", async () => {
    mocks.getSession.mockResolvedValueOnce({ user: { id: "u1", name: "Ada", email: "ada@example.test" } });
    expect(await readSession()).toEqual({ userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false });
    mocks.getSession.mockResolvedValueOnce({ user: { id: "u2", name: "Demo", email: "demo@example.test" } });
    expect(await readSession()).toMatchObject({ userId: "u2", isDemo: true });
  });

  // Isolation test: verifySession redirects anonymous visitors to /signin.
  // Why: workspace pages must never render for a visitor without a session (the proxy check is only optimistic).
  it("redirects to sign-in without a session", async () => {
    mocks.getSession.mockResolvedValue(null);
    await expect(verifySession()).rejects.toThrow("redirect:/signin");
  });

  // Isolation test: getCurrentUser returns the session user with the profile loaded for that user id.
  // Why: pages must load the signed-in user's own profile, never one picked by the client.
  it("adds the user's profile", async () => {
    mocks.getSession.mockResolvedValue({ user: { id: "u1", name: "Ada", email: "ada@example.test" } });
    const profile = { displayName: "Ada", xHandle: "", niche: "other", topics: "", updatedAt: null };
    mocks.getProfile.mockResolvedValue(profile);
    expect(await getCurrentUser()).toEqual({ userId: "u1", name: "Ada", email: "ada@example.test", isDemo: false, profile });
    expect(mocks.getProfile).toHaveBeenCalledWith("u1", "Ada");
  });
});
