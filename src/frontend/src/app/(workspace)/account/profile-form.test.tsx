// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Profile } from "@/lib/profile-store";

import { ProfileForm } from "./profile-form";

const mocks = vi.hoisted(() => ({ updateProfile: vi.fn() }));
vi.mock("@/app/actions/account", () => ({ updateProfile: mocks.updateProfile }));

const PROFILE: Profile = {
  displayName: "Ada",
  xHandle: "ada_ml",
  niche: "product",
  topics: "LLM evaluation, open models",
  updatedAt: null,
};

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

// Isolation tests of the profile form (the updateProfile server action is faked).
describe("ProfileForm", () => {
  // Isolation test: the fields start from the stored profile, and saving sends the edited values to the server
  // action and shows "Saved".
  // Why: the profile picks peer accounts and the drafting voice; edits must reach the server intact.
  it("saves the edited profile", async () => {
    mocks.updateProfile.mockResolvedValue({ ok: true });
    const user = userEvent.setup();
    render(<ProfileForm profile={PROFILE} readOnly={false} />);
    expect((screen.getByLabelText("Display name") as HTMLInputElement).value).toBe("Ada");
    expect((screen.getByLabelText("X handle") as HTMLInputElement).value).toBe("ada_ml");
    expect((screen.getByLabelText("Niche") as HTMLSelectElement).value).toBe("product");
    expect(screen.getByRole("option", { name: "AI / ML research" })).toBeTruthy();

    await user.clear(screen.getByLabelText("What you post about"));
    await user.type(screen.getByLabelText("What you post about"), "post-training");
    await user.selectOptions(screen.getByLabelText("Niche"), "indie_builder");
    await user.click(screen.getByRole("button", { name: "Save profile" }));

    expect(await screen.findByText("Saved")).toBeTruthy();
    const form = mocks.updateProfile.mock.calls[0][1] as FormData;
    expect(Object.fromEntries(form)).toEqual({
      displayName: "Ada",
      xHandle: "ada_ml",
      niche: "indie_builder",
      topics: "post-training",
    });
  });

  // Isolation test: a validation error returned by the server action is shown as an alert.
  // Why: server-side checks (e.g. an invalid X handle) must be visible to the user.
  it("shows server validation errors", async () => {
    mocks.updateProfile.mockResolvedValue({ error: "Use 1-15 letters, numbers or underscores" });
    const user = userEvent.setup();
    render(<ProfileForm profile={PROFILE} readOnly={false} />);
    await user.click(screen.getByRole("button", { name: "Save profile" }));
    expect((await screen.findByRole("alert")).textContent).toBe("Use 1-15 letters, numbers or underscores");
    expect(screen.queryByText("Saved")).toBeNull();
  });

  // Isolation test: in the demo workspace every field and the save button are disabled with a read-only note.
  // Why: the shared demo profile must not be editable by visitors.
  it("is read-only in the demo workspace", () => {
    render(<ProfileForm profile={PROFILE} readOnly />);
    expect(screen.getByLabelText("Display name").matches(":disabled")).toBe(true); // via the disabled fieldset
    expect((screen.getByRole("button", { name: "Save profile" }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText("The demo workspace is read-only.")).toBeTruthy();
  });
});
