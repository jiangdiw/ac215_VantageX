// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BlueskyForm } from "./bluesky-form";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Stubs fetch with one answer per method; `answers` maps "GET" | "PUT" | "DELETE" to a body and status. */
function mockApi(answers: Record<string, { body: unknown; status?: number }>) {
  const fn = vi.fn(async (_url: string, init?: RequestInit) => {
    const answer = answers[init?.method ?? "GET"];
    return new Response(JSON.stringify(answer.body), { status: answer.status ?? 200 });
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("BlueskyForm", () => {
  // Isolation test: a connected account shows its handle and can be disconnected, which returns the form.
  // Why: the user must see which account will publish and be able to replace it.
  it("shows the connected handle and disconnects", async () => {
    const fn = mockApi({ GET: { body: { connected: true, handle: "ada.bsky.social" } }, DELETE: { body: { connected: false, handle: null } } });
    render(<BlueskyForm />);
    expect(await screen.findByText("@ada.bsky.social")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));
    expect(await screen.findByRole("button", { name: "Connect Bluesky" })).toBeTruthy();
    expect(fn.mock.calls.some(([, init]) => (init as RequestInit)?.method === "DELETE")).toBe(true);
  });

  // Isolation test: connecting sends the handle and app password to the server and shows the connected account.
  // Why: the password goes only to our API over the connection, and the form clears it after saving.
  it("connects with a handle and app password", async () => {
    const fn = mockApi({
      GET: { body: { connected: false, handle: null } },
      PUT: { body: { connected: true, handle: "ada.bsky.social" } },
    });
    const { container } = render(<BlueskyForm />);
    await screen.findByRole("button", { name: "Connect Bluesky" });
    fireEvent.change(container.querySelector('input[name="identifier"]')!, { target: { value: "ada.bsky.social" } });
    fireEvent.change(container.querySelector('input[name="appPassword"]')!, { target: { value: "abcd-efgh-ijkl-mnop" } });
    fireEvent.click(screen.getByRole("button", { name: "Connect Bluesky" }));
    expect(await screen.findByText("@ada.bsky.social")).toBeTruthy();
    const put = fn.mock.calls.find(([, init]) => (init as RequestInit)?.method === "PUT")!;
    expect(JSON.parse(String((put[1] as RequestInit).body))).toEqual({
      identifier: "ada.bsky.social",
      appPassword: "abcd-efgh-ijkl-mnop",
    });
  });

  // Isolation test: a refused login shows Bluesky's message and stays on the form.
  // Why: the user needs to correct the app password, so the form must remain usable.
  it("shows a refused login and keeps the form", async () => {
    mockApi({
      GET: { body: { connected: false, handle: null } },
      PUT: { body: { error: "Bluesky did not accept that handle or app password." }, status: 400 },
    });
    const { container } = render(<BlueskyForm />);
    await screen.findByRole("button", { name: "Connect Bluesky" });
    fireEvent.change(container.querySelector('input[name="identifier"]')!, { target: { value: "ada.bsky.social" } });
    fireEvent.change(container.querySelector('input[name="appPassword"]')!, { target: { value: "wrong-pass-1234" } });
    fireEvent.click(screen.getByRole("button", { name: "Connect Bluesky" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Bluesky did not accept that handle or app password.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Connect Bluesky" })).toBeTruthy();
  });
});
