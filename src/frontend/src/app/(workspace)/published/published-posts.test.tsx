// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { PublishedPosts } from "./published-posts";

afterEach(cleanup);

const LONG = "Three things I learned about LLM evaluation in clinical research. ".repeat(4).trim();

describe("PublishedPosts", () => {
  // Isolation test: each published post is shown in full, with a link to the post on Bluesky.
  // Why: this page exists to review what went out, so the text must not be cut short.
  it("shows every post in full with a link to Bluesky", () => {
    render(
      <PublishedPosts
        posts={[{ id: "p1", text: LONG, url: "https://bsky.app/profile/x.bsky.social/post/3kx", createdAt: "2026-12-08T00:00:00.000Z" }]}
      />,
    );
    expect(screen.getByText(LONG)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open on Bluesky" }).getAttribute("href")).toBe("https://bsky.app/profile/x.bsky.social/post/3kx");
  });

  // Isolation test: with nothing published, the page says where published posts will appear.
  // Why: an empty page should explain itself rather than look broken.
  it("explains an empty list", () => {
    render(<PublishedPosts posts={[]} />);
    expect(screen.getByText(/Nothing published yet/)).toBeTruthy();
  });
});
