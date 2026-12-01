// @vitest-environment jsdom
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { SignInMethods } from "./sign-in-methods";

const mocks = vi.hoisted(() => ({
  router: { refresh: vi.fn() },
  setPassword: vi.fn(),
  auth: { linkSocial: vi.fn(), changePassword: vi.fn() },
}));
vi.mock("next/navigation", () => ({ useRouter: () => mocks.router }));
vi.mock("@/app/actions/account", () => ({ setPassword: mocks.setPassword }));
vi.mock("@/lib/auth-client", () => ({ authClient: mocks.auth }));

/** Fills the password form (clearing earlier input): current password (when shown), new password and confirmation. */
async function fillPasswords(user: ReturnType<typeof userEvent.setup>, next: string, confirm = next, current?: string) {
  const fields: Array<[string, string | undefined]> = [["Current password", current], ["New password", next], ["Confirm", confirm]];
  for (const [label, value] of fields) {
    if (value === undefined) continue;
    await user.clear(screen.getByLabelText(label));
    await user.type(screen.getByLabelText(label), value);
  }
}

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

// Isolation tests of the account's sign-in methods (auth client, server action and router are faked).
describe("SignInMethods: Google", () => {
  // Isolation test: a linked Google account shows "Connected" and no connect button.
  // Why: users must see which sign-in methods they already have.
  it("shows a connected Google account", () => {
    render(<SignInMethods hasPassword hasGoogle googleAvailable />);
    expect(screen.getByText(/Connected\. You can sign in with Google\./)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Connect Google" })).toBeNull();
  });

  // Isolation test: "Connect Google" links the account and refreshes on success, and shows the error otherwise.
  // Why: linking can fail (e.g. the Google account belongs to another user) and must say why.
  it("connects Google and reports link errors", async () => {
    mocks.auth.linkSocial
      .mockResolvedValueOnce({ error: null })
      .mockResolvedValueOnce({ error: { message: "Account already linked to another user" } })
      .mockResolvedValueOnce({ error: {} });
    const user = userEvent.setup();
    render(<SignInMethods hasPassword hasGoogle={false} googleAvailable />);
    const button = screen.getByRole("button", { name: "Connect Google" });

    await user.click(button);
    await waitFor(() => expect(mocks.router.refresh).toHaveBeenCalled());
    expect(mocks.auth.linkSocial).toHaveBeenCalledWith({ provider: "google", callbackURL: "/account" });
    await user.click(button);
    expect((await screen.findByRole("alert")).textContent).toBe("Account already linked to another user");
    await user.click(button);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Could not connect Google"));
  });

  // Isolation test: when Google is not configured on the deployment, the connect button is disabled with a reason.
  // Why: clicking would fail on the server; the title explains why the option is unavailable.
  it("disables Google when it is not configured", () => {
    render(<SignInMethods hasPassword={false} hasGoogle={false} googleAvailable={false} />);
    const button = screen.getByRole("button", { name: "Connect Google" }) as HTMLButtonElement;
    expect(button.disabled).toBe(true);
    expect(button.title).toBe("Google sign-in is not configured");
  });
});

// Isolation tests of the password part of SignInMethods (set a first password, change an existing one).
describe("SignInMethods: password", () => {
  // Isolation test: a Google-only account gets the "Set password" form, which calls the setPassword server action
  // and shows its success message or its error.
  // Why: Google-only users need a way to add email sign-in; server validation errors must be visible.
  it("sets a first password via the server action", async () => {
    mocks.setPassword
      .mockResolvedValueOnce({ error: "Use at least 10 characters" })
      .mockResolvedValueOnce({ ok: true });
    const user = userEvent.setup();
    render(<SignInMethods hasPassword={false} hasGoogle googleAvailable />);
    expect(screen.getByText(/Add a password to also sign in/)).toBeTruthy();
    expect(screen.queryByLabelText("Current password")).toBeNull();

    await fillPasswords(user, "longenough1");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Use at least 10 characters");
    const form = mocks.setPassword.mock.calls[0][1] as FormData;
    expect(form.get("password")).toBe("longenough1");
    expect(form.get("confirm")).toBe("longenough1");

    await fillPasswords(user, "longenough1");
    await user.click(screen.getByRole("button", { name: "Set password" }));
    expect(await screen.findByText(/Password set\. You can now sign in with email too\./)).toBeTruthy();
  });

  // Isolation test: changing a password checks that both new fields match before calling the auth client, then
  // revokes other sessions and shows success or the server's error.
  // Why: a typo in the new password would lock users out; other sessions must end after a password change.
  it("changes an existing password", async () => {
    mocks.auth.changePassword
      .mockResolvedValueOnce({ error: { message: "Invalid password" } })
      .mockResolvedValueOnce({ error: {} })
      .mockResolvedValueOnce({ error: null });
    const user = userEvent.setup();
    render(<SignInMethods hasPassword hasGoogle={false} googleAvailable />);
    expect(screen.getByText("You can sign in with your email and password.")).toBeTruthy();
    const submit = screen.getByRole("button", { name: "Change password" });

    await fillPasswords(user, "new-password-1", "new-password-2", "old-password-0");
    await user.click(submit);
    expect((await screen.findByRole("alert")).textContent).toBe("Passwords do not match");
    expect(mocks.auth.changePassword).not.toHaveBeenCalled();

    await fillPasswords(user, "new-password-1", "new-password-1", "old-password-0");
    await user.click(submit);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Invalid password"));
    expect(mocks.auth.changePassword).toHaveBeenCalledWith({
      currentPassword: "old-password-0",
      newPassword: "new-password-1",
      revokeOtherSessions: true,
    });

    await fillPasswords(user, "new-password-1", "new-password-1", "old-password-0");
    await user.click(submit);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toBe("Could not change the password"));

    await fillPasswords(user, "new-password-1", "new-password-1", "old-password-0");
    await user.click(submit);
    expect(await screen.findByText("Password changed")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
