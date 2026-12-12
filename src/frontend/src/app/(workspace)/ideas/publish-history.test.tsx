// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PublishHistory } from "./publish-history";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Stubs fetch: GET /api/saved-drafts and /api/bluesky/posts return the given lists; DELETE answers `deleteStatus`. */
function mockApi(drafts: unknown[], posts: unknown[], deleteStatus = 204) {
  const fn = vi.fn(async (url: string, init?: RequestInit) => {
    if (init?.method === "DELETE") return new Response(null, { status: deleteStatus });
    if (url === "/api/saved-drafts") return new Response(JSON.stringify({ drafts }), { status: 200 });
    if (url === "/api/bluesky/posts") return new Response(JSON.stringify({ posts }), { status: 200 });
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

describe("PublishHistory", () => {
  // Isolation test: the saved drafts and the published posts are listed, and a published post links to Bluesky.
  // Why: the user needs to see what they kept and what already went out.
  it("lists saved drafts and published posts", async () => {
    mockApi(
      [{ id: "d1", text: "Saved idea draft", idea: "idea", createdAt: "2026-12-08T00:00:00.000Z" }],
      [{ id: "p1", text: "Live post", url: "https://bsky.app/profile/x.bsky.social/post/1", createdAt: "2026-12-08T00:00:00.000Z" }],
    );
    render(<PublishHistory version={0} onPublished={() => undefined} />);
    expect(await screen.findByText("Saved idea draft")).toBeTruthy();
    expect(screen.getByText("Live post")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open on Bluesky" }).getAttribute("href")).toBe("https://bsky.app/profile/x.bsky.social/post/1");
  });

  // Isolation test: deleting a saved draft sends DELETE for it and removes it from the list.
  // Why: a saved draft the user no longer wants must disappear from the list.
  it("deletes a saved draft", async () => {
    const fn = mockApi([{ id: "d1", text: "Saved idea draft", idea: "", createdAt: "2026-12-08T00:00:00.000Z" }], []);
    render(<PublishHistory version={0} onPublished={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Save a draft to keep it here and publish it later.")).toBeTruthy();
    expect(fn.mock.calls.some(([url, init]) => url === "/api/saved-drafts/d1" && (init as RequestInit)?.method === "DELETE")).toBe(true);
  });

  // Isolation test: a draft that is already gone (404, for example after a double click) disappears without an error.
  // Why: the first delete already worked; showing "could not delete" would mislead the user.
  it("treats an already deleted draft as removed", async () => {
    mockApi([{ id: "d1", text: "Saved idea draft", idea: "", createdAt: "2026-12-08T00:00:00.000Z" }], [], 404);
    render(<PublishHistory version={0} onPublished={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Save a draft to keep it here and publish it later.")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  // Isolation test: when there is nothing saved or published, the card says what it is for.
  // Why: an empty card should explain itself rather than look broken.
  it("explains an empty history", async () => {
    mockApi([], []);
    render(<PublishHistory version={0} onPublished={() => undefined} />);
    expect(await screen.findByText("Posts you publish from here are listed here.")).toBeTruthy();
  });
});
