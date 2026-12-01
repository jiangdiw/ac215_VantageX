// @vitest-environment jsdom
import { within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "@/lib/dal";
import { renderServer } from "@/test/render-server";

import AccountPage from "./page";

const mocks = vi.hoisted(() => ({
  getCurrentUser: vi.fn(),
  listUserAccounts: vi.fn(),
  googleEnabled: vi.fn(() => false),
}));
vi.mock("@/lib/dal", () => ({ getCurrentUser: mocks.getCurrentUser }));
vi.mock("@/lib/auth", () => ({
  getAuth: async () => ({ api: { listUserAccounts: mocks.listUserAccounts } }),
  googleEnabled: mocks.googleEnabled,
}));
vi.mock("next/headers", () => ({ headers: async () => new Headers() }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh: vi.fn() }) }));
vi.mock("@/app/actions/auth", () => ({ signOut: vi.fn() }));
vi.mock("@/app/actions/account", () => ({ updateProfile: vi.fn(), setPassword: vi.fn() }));
vi.mock("@/lib/auth-client", () => ({ authClient: {} }));

/** A signed-in user as getCurrentUser returns it. */
function user(overrides: Partial<CurrentUser> = {}): CurrentUser {
  return {
    userId: "u1",
    name: "Ada Lovelace",
    email: "ada@example.com",
    isDemo: false,
    profile: { displayName: "Ada", xHandle: "ada_ml", niche: "ai_ml_research", topics: "evals", updatedAt: null },
    ...overrides,
  };
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => {
  document.body.innerHTML = "";
});

// Isolation tests of the account page (server component; session, Better Auth and server actions are faked).
describe("AccountPage", () => {
  // Isolation test: a personal account sees its profile form, sign-in methods built from its linked providers,
  // its email, "Personal" workspace badge and a sign-out button.
  // Why: the page decides which sign-in options to show from the accounts Better Auth reports.
  it("shows profile, sign-in methods and session for a personal account", async () => {
    mocks.getCurrentUser.mockResolvedValue(user());
    mocks.listUserAccounts.mockResolvedValue([{ providerId: "google" }]);
    const view = within(await renderServer(<AccountPage />));

    expect(view.getByRole("heading", { level: 1, name: "Account" })).toBeTruthy();
    expect((view.getByLabelText("Display name") as HTMLInputElement).value).toBe("Ada");
    expect(view.getByRole("heading", { name: "Sign-in methods" })).toBeTruthy();
    expect(view.getByText(/Connected\. You can sign in with Google\./)).toBeTruthy();
    expect(view.getByRole("button", { name: /Set password/ })).toBeTruthy(); // no "credential" provider yet
    expect(view.getByText("Personal")).toBeTruthy();
    expect(view.getByText("ada@example.com")).toBeTruthy();
    expect(view.getByRole("button", { name: /Sign out/ })).toBeTruthy();
  });

  // Isolation test: the demo account sees a read-only profile, a "Demo" badge and no sign-in methods section.
  // Why: visitors of the shared demo must not change its password or linked accounts.
  it("hides sign-in methods in the demo workspace", async () => {
    mocks.getCurrentUser.mockResolvedValue(user({ isDemo: true, email: "demo@vantagex.app" }));
    mocks.listUserAccounts.mockResolvedValue([{ providerId: "credential" }]);
    const view = within(await renderServer(<AccountPage />));

    expect(view.queryByRole("heading", { name: "Sign-in methods" })).toBeNull();
    expect(view.getByText("The demo workspace is read-only.")).toBeTruthy();
    expect(view.getByText("Demo")).toBeTruthy();
  });
});
