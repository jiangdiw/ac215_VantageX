// @vitest-environment jsdom
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderServer } from "@/test/render-server";

import { SignInPanel } from "./forms";
import SignInPage from "./page";

const mocks = vi.hoisted(() => ({
  params: new URLSearchParams(),
  router: { push: vi.fn(), refresh: vi.fn() },
  signInDemo: vi.fn(),
  googleEnabled: vi.fn(() => true),
  auth: {
    signIn: { email: vi.fn(), social: vi.fn() },
    signUp: { email: vi.fn() },
  },
}));
vi.mock("next/navigation", () => ({ useRouter: () => mocks.router, useSearchParams: () => mocks.params }));
vi.mock("next/server", () => ({ connection: async () => {} }));
vi.mock("@/app/actions/auth", () => ({ signInDemo: mocks.signInDemo }));
vi.mock("@/lib/auth-client", () => ({ authClient: mocks.auth }));
vi.mock("@/lib/auth", () => ({ googleEnabled: mocks.googleEnabled }));

/** Replaces the text of the labelled field with the given value. */
async function fill(user: ReturnType<typeof userEvent.setup>, label: string, value: string) {
  await user.clear(screen.getByLabelText(label));
  await user.type(screen.getByLabelText(label), value);
}

/** Fills the email and password fields (a valid 10+ character password) with the given user-event instance. */
async function fillCredentials(user: ReturnType<typeof userEvent.setup>) {
  await fill(user, "Email", "ada@example.com");
  await fill(user, "Password", "correct-horse-battery");
}

beforeEach(() => {
  mocks.params = new URLSearchParams();
  vi.clearAllMocks();
});
afterEach(() => {
  cleanup();
  document.body.innerHTML = "";
});

// Isolation tests of the sign-in panel (auth client, server action, router and URL search params are faked).
describe("SignInPanel", () => {
  // Isolation test: signing in with email calls the auth client, then goes to the safe ?next= path and refreshes.
  // Why: after login users must land where they were going, and only on same-site paths.
  it("signs in with email and redirects to next", async () => {
    mocks.params = new URLSearchParams("next=/library");
    mocks.auth.signIn.email.mockResolvedValue({ error: null });
    const user = userEvent.setup();
    render(<SignInPanel google={false} demo={false} />);
    await fillCredentials(user);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));

    await waitFor(() => expect(mocks.router.push).toHaveBeenCalledWith("/library"));
    expect(mocks.auth.signIn.email).toHaveBeenCalledWith({ email: "ada@example.com", password: "correct-horse-battery" });
    expect(mocks.router.refresh).toHaveBeenCalled();
    expect(screen.queryByRole("button", { name: /Continue with Google/ })).toBeNull();
    expect(screen.queryByRole("button", { name: /demo workspace/ })).toBeNull();
  });

  // Isolation test: a protocol-relative ?next=//evil.example is ignored and the user goes to /overview.
  // Why: prevents open redirects to other sites after login.
  it("ignores unsafe next targets", async () => {
    mocks.params = new URLSearchParams("next=//evil.example");
    mocks.auth.signIn.email.mockResolvedValue({ error: null });
    const user = userEvent.setup();
    render(<SignInPanel google={false} demo={false} />);
    await fillCredentials(user);
    await user.click(screen.getByRole("button", { name: "Sign in with email" }));
    await waitFor(() => expect(mocks.router.push).toHaveBeenCalledWith("/overview"));
  });

  // Isolation test: the "Create account" tab adds a Name field, calls sign-up with the name, and shows the error
  // returned by the auth server (or a generic one when it has no message).
  // Why: sign-up failures such as an existing email must be explained, and no redirect must happen.
  it("creates an account and shows sign-up errors", async () => {
    mocks.auth.signUp.email
      .mockResolvedValueOnce({ error: { message: "User already exists" } })
      .mockResolvedValueOnce({ error: {} });
    const user = userEvent.setup();
    render(<SignInPanel google={false} demo={false} />);
    expect(screen.queryByLabelText("Name")).toBeNull();
    await user.click(screen.getByRole("tab", { name: "Create account" }));
    expect(screen.getByRole("tab", { name: "Create account" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByLabelText("Password").getAttribute("autocomplete")).toBe("new-password");
    await fill(user, "Name", "Ada");
    await fillCredentials(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect((await screen.findByRole("alert")).textContent).toBe("User already exists");
    expect(mocks.auth.signUp.email).toHaveBeenCalledWith({
      email: "ada@example.com",
      password: "correct-horse-battery",
      name: "Ada",
    });
    expect(mocks.router.push).not.toHaveBeenCalled();

    await fill(user, "Name", "Ada");
    await fillCredentials(user);
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Something went wrong"));

    await user.click(screen.getByRole("tab", { name: "Sign in" }));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  // Isolation test: OAuth error codes in the URL become readable messages; unknown codes get a generic message.
  // Why: Google sign-in returns here with ?error=...; users need to know what to do next.
  it.each([
    ["account_not_linked", /already exists\. Sign in with your password/],
    ["oauth_provider_not_found", /Google sign-in is not configured/],
    ["weird", /Sign-in failed\. Try again\./],
  ])("explains the OAuth error %s", (code, message) => {
    mocks.params = new URLSearchParams(`error=${code}`);
    render(<SignInPanel google demo={false} />);
    expect(screen.getByRole("alert").textContent).toMatch(message);
  });

  // Isolation test: "Continue with Google" starts the Google flow with the next path as callback.
  // Why: the Google button must send users back to the page they asked for, and errors back to /signin.
  it("starts Google sign-in", async () => {
    mocks.params = new URLSearchParams("next=/ideas");
    const user = userEvent.setup();
    render(<SignInPanel google demo={false} />);
    await user.click(screen.getByRole("button", { name: /Continue with Google/ }));
    expect(mocks.auth.signIn.social).toHaveBeenCalledWith({
      provider: "google",
      callbackURL: "/ideas",
      errorCallbackURL: "/signin",
    });
  });

  // Isolation test: the demo button submits the demo server action with the next path and shows its error.
  // Why: the demo entry is how graders and visitors try the app; a misconfigured demo must say so.
  it("opens the demo workspace and shows demo errors", async () => {
    mocks.params = new URLSearchParams("next=/library");
    mocks.signInDemo.mockResolvedValue({ error: "The demo workspace is not configured on this deployment." });
    const user = userEvent.setup();
    render(<SignInPanel google={false} demo />);
    await user.click(screen.getByRole("button", { name: /Open the demo workspace/ }));
    expect(await screen.findByText("The demo workspace is not configured on this deployment.")).toBeTruthy();
    const form = mocks.signInDemo.mock.calls[0][1] as FormData;
    expect(form.get("next")).toBe("/library");
  });
});

// Isolation test of the sign-in page (server component rendered to HTML; deployment config is faked).
describe("SignInPage", () => {
  // Isolation test: the page renders its heading and the panel with the Google button when Google is configured
  // and the demo button when a demo password is set.
  // Why: the page reads deployment config at request time to decide which sign-in options to offer.
  it("offers the configured sign-in options", async () => {
    vi.stubEnv("DEMO_USER_PASSWORD", "demo-secret-value");
    const view = within(await renderServer(<SignInPage />));
    vi.unstubAllEnvs();
    expect(view.getByRole("heading", { name: "Sign in to your workspace" })).toBeTruthy();
    expect(view.getByRole("button", { name: /Continue with Google/ })).toBeTruthy();
    expect(view.getByRole("button", { name: /Open the demo workspace/ })).toBeTruthy();
  });
});
