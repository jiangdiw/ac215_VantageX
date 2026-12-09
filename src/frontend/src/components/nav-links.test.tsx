// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { NavLinks } from "./nav-links";

const nav = vi.hoisted(() => ({ pathname: "/overview" }));
vi.mock("next/navigation", () => ({ usePathname: () => nav.pathname }));
vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

afterEach(cleanup);

// Isolation tests of the workspace navigation (the Next.js pathname hook is faked).
describe("NavLinks", () => {
  // Isolation test: on a nested ideas URL, "Ideas and drafts" is the current page and the other links are not.
  // Why: users need to see where they are; nested routes (e.g. /ideas/123) must keep their section highlighted.
  it("marks the section of the current path, including nested routes", () => {
    nav.pathname = "/ideas/run-1";
    render(<NavLinks />);
    expect(screen.getByRole("link", { name: "Ideas and drafts" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Overview" }).getAttribute("aria-current")).toBeNull();
    expect(screen.getByRole("link", { name: "Source library" }).getAttribute("href")).toBe("/library");
  });

  // Isolation test: a trend page (/trends/<name>) keeps "Trend radar" highlighted.
  // Why: trend pages are reached from the radar; the sidebar must show which section they belong to.
  it("marks Trend radar on a trend page", () => {
    nav.pathname = "/trends/qwen3.8";
    render(<NavLinks />);
    expect(screen.getByRole("link", { name: "Trend radar" }).getAttribute("aria-current")).toBe("page");
    expect(screen.getByRole("link", { name: "Trend radar" }).getAttribute("href")).toBe("/trends");
  });

  // Isolation test: the full sidebar shows "Published" as a disabled entry with a "Soon" tag, not as a link.
  // Why: the page is not ready; it must be visible as planned but not navigable from the menu.
  it("shows unreleased sections as disabled", () => {
    nav.pathname = "/overview";
    render(<NavLinks />);
    const soon = screen.getByText("Published").closest("span")!;
    expect(soon.getAttribute("aria-disabled")).toBe("true");
    expect(screen.getByText("Soon")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Published/ })).toBeNull();
  });

  // Isolation test: the compact (mobile) bar shows icon-only links with titles and hides unreleased sections.
  // Why: the phone top bar has no room for labels; titles keep the links identifiable.
  it("compact mode shows icon links only", () => {
    nav.pathname = "/library";
    render(<NavLinks compact />);
    const links = screen.getAllByRole("link");
    expect(links).toHaveLength(4);
    for (const l of links) expect(l.textContent).toBe("");
    expect(screen.getByTitle("Source library").getAttribute("aria-current")).toBe("page");
    expect(screen.queryByText("Published")).toBeNull();
  });
});
