// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import PublishedPage from "./page";

vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

afterEach(cleanup);

// Unit test of the "Published" placeholder page (static content, no dependencies besides next/link).
describe("PublishedPage", () => {
  // Unit test: the page is marked "Coming soon", lists the three planned features and links to the drafting studio.
  // Why: the page is reachable by URL before the feature ships; it must not look broken and must offer a next step.
  it("explains the planned features", () => {
    render(<PublishedPage />);
    expect(screen.getByRole("heading", { level: 1, name: "Published" })).toBeTruthy();
    expect(screen.getByText("Coming soon")).toBeTruthy();
    for (const title of ["24-hour snapshot", "Review with the agent", "Next experiment"]) {
      expect(screen.getByText(title)).toBeTruthy();
    }
    expect(screen.getByRole("link", { name: "Draft a post meanwhile" }).getAttribute("href")).toBe("/ideas");
  });
});
