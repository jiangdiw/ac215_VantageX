// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactElement, ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StudioLink } from "./studio";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

// The studio is tested on its own (studio.test.tsx); here a stub shows which deep-link values it receives.
vi.mock("./studio", () => ({
  Studio: ({ initial }: { initial: StudioLink }) => <p data-testid="studio">{JSON.stringify(initial)}</p>,
}));

import IdeasPage, { metadata } from "./page";

afterEach(cleanup);

type Params = { [key: string]: string | string[] | undefined };

/**
 * Render the page's header, then resolve the async deep-link component inside its Suspense boundary by calling it
 * as a function (React's client renderer does not run async server components) and render what it returns.
 */
async function renderPage(params: Params) {
  const page = IdeasPage({ searchParams: Promise.resolve(params) }) as ReactElement<{ children: ReactElement[] }>;
  const [header, suspense] = page.props.children;
  const link = (suspense as ReactElement<{ children: ReactElement<{ searchParams: Promise<Params> }> }>).props.children;
  const resolve = link.type as (p: { searchParams: Promise<Params> }) => Promise<ReactElement>;
  const studio = await resolve(link.props);
  render(
    <>
      {header}
      {studio}
    </>,
  );
}

// Isolation tests of the Ideas page (server component) with the search params faked and the studio stubbed.
describe("IdeasPage", () => {
  // Isolation test: the page shows its header and passes ?source, ?run and ?idea to the studio, taking the first of repeated values.
  // Why: the library and history link here with these parameters; a lost value opens the wrong run or source.
  it("passes deep-link parameters to the studio", async () => {
    await renderPage({ source: ["m1", "m2"], run: "r1", idea: "An idea" });
    expect(metadata.title).toBe("Ideas and drafts");
    expect(screen.getByRole("heading", { name: "Ideas and drafts" })).toBeTruthy();
    expect(JSON.parse(screen.getByTestId("studio").textContent!)).toEqual({ source: "m1", run: "r1", idea: "An idea" });
  });

  // Isolation test: without parameters every deep-link value is null.
  // Why: a plain visit must open an empty studio rather than a run or source called "undefined".
  it("uses null for missing parameters", async () => {
    await renderPage({});
    expect(JSON.parse(screen.getByTestId("studio").textContent!)).toEqual({ source: null, run: null, idea: null });
  });
});
