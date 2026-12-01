// @vitest-environment jsdom
import { within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "@/lib/dal";
import { renderServer } from "@/test/render-server";

import { AppShell } from "./app-shell";

const dal = vi.hoisted(() => ({ getCurrentUser: vi.fn() }));
vi.mock("@/lib/dal", () => dal);
vi.mock("next/navigation", () => ({ usePathname: () => "/library" }));
vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

/** A signed-in user as getCurrentUser returns it (profile from the profile store). */
function user(overrides: Partial<CurrentUser> = {}): CurrentUser {
  return {
    userId: "u1",
    name: "Ada Lovelace",
    email: "ada@example.com",
    isDemo: false,
    profile: { displayName: "", xHandle: "ada", niche: "ai_ml_research", topics: "evals", updatedAt: null },
    ...overrides,
  };
}

beforeEach(() => dal.getCurrentUser.mockReset());
afterEach(() => {
  document.body.innerHTML = "";
});

// Isolation tests of the AppShell layout (server component; the session lookup and Next.js router are faked).
describe("AppShell", () => {
  // Isolation test: renders the shell with a personal account and checks the brand, the "New draft" link, the
  // navigation, the page content and the user menu with the account name and initial.
  // Why: every workspace page is wrapped in this shell; a broken user menu or nav hides the whole app.
  it("shows navigation, page content and the signed-in user's menu", async () => {
    dal.getCurrentUser.mockResolvedValue(user());
    const view = within(await renderServer(<AppShell><p>Page body</p></AppShell>));

    expect(view.getByText("Page body")).toBeTruthy();
    expect(view.getAllByText("VantageX").length).toBe(2); // desktop sidebar + mobile top bar
    expect(view.getByRole("link", { name: /New draft/ }).getAttribute("href")).toBe("/ideas");
    expect(view.getAllByRole("navigation", { name: "Workspace" }).length).toBe(2);
    const menu = view.getByRole("link", { name: /Ada Lovelace/ });
    expect(menu.getAttribute("href")).toBe("/account");
    expect(menu.textContent).toContain("A");
    expect(menu.textContent).toContain("Personal workspace");
  });

  // Isolation test: a demo user with a display name shows that name, its initial and "Demo workspace".
  // Why: the menu must tell people they are in the shared, read-only demo and prefer their chosen display name.
  it("labels the demo workspace and prefers the display name", async () => {
    dal.getCurrentUser.mockResolvedValue(
      user({ isDemo: true, profile: { displayName: "zed", xHandle: "", niche: "other", topics: "", updatedAt: null } }),
    );
    const view = within(await renderServer(<AppShell>x</AppShell>));
    const menu = view.getByRole("link", { name: /zed/ });
    expect(menu.textContent).toContain("Z");
    expect(menu.textContent).toContain("Demo workspace");
    expect(view.queryByText("Ada Lovelace")).toBeNull();
  });
});
