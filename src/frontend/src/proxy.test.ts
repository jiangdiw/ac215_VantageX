import { NextRequest } from "next/server";
import { beforeEach, describe, expect, it, vi } from "vitest";

const getSessionCookie = vi.hoisted(() => vi.fn());
vi.mock("better-auth/cookies", () => ({ getSessionCookie }));

const { config, proxy } = await import("./proxy");

/** A request for `path` on the app's origin. */
const req = (path: string) => new NextRequest(`http://localhost:3000${path}`);

beforeEach(() => getSessionCookie.mockReset());

// proxy(): optimistic redirect of visitors without a session cookie away from workspace pages. Isolation tests (cookie reader faked).
describe("proxy", () => {
  // Isolation test: proxy redirects a workspace URL without a session cookie to /signin, keeping path and query in `next`.
  // Why: visitors land on sign-in and return to the page they asked for afterwards.
  it("redirects visitors without a session to sign-in", () => {
    getSessionCookie.mockReturnValue(null);
    const res = proxy(req("/library/abc?tab=pdf"));
    expect(res.status).toBe(307);
    const location = new URL(res.headers.get("location") ?? "");
    expect(location.pathname).toBe("/signin");
    expect(location.searchParams.get("next")).toBe("/library/abc?tab=pdf");
  });

  // Isolation test: proxy lets a request with a session cookie through, and ignores paths that only share a prefix.
  // Why: signed-in users must reach the workspace; "/libraryx" is not a workspace page and must not be redirected.
  it("lets sessions and non-workspace paths through", () => {
    getSessionCookie.mockReturnValue("token");
    expect(proxy(req("/overview")).headers.get("location")).toBeNull();
    getSessionCookie.mockReturnValue(null);
    expect(proxy(req("/libraryx")).headers.get("location")).toBeNull();
    expect(proxy(req("/")).headers.get("location")).toBeNull();
  });

  // Unit test: the proxy matcher covers every workspace section.
  // Why: a section missing from the matcher would skip the redirect entirely.
  it("matches every workspace section", () => {
    expect(config.matcher).toEqual(["/overview/:path*", "/library/:path*", "/ideas/:path*", "/published/:path*", "/account/:path*", "/trends/:path*"]);
  });
});
