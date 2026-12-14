// @vitest-environment jsdom
import { within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderServer } from "@/test/render-server";

const mocks = vi.hoisted(() => ({ getCurrentUser: vi.fn(), getTrendList: vi.fn(), getTrendsForUser: vi.fn() }));
vi.mock("@/lib/for-you", () => ({ getTrendsForUser: mocks.getTrendsForUser }));
vi.mock("@/lib/dal", () => ({ getCurrentUser: mocks.getCurrentUser }));
vi.mock("@/lib/trends", async () => {
  const { TrendsError } = await vi.importActual<typeof import("@/lib/trends")>("@/lib/trends");
  return { TrendsError, getTrendList: mocks.getTrendList };
});
// The radar chart is a client component with its own tests (overview/trend-radar.test.tsx).
vi.mock("../overview/trend-radar", () => ({ TrendRadar: () => "trend radar placeholder" }));
vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

const { default: TrendsPage } = await import("./page");
const { TrendsError } = await import("@/lib/trends");

const item = (name: string, since: string | null) => ({ name, display: name.toUpperCase(), score: 0.8, sources: ["arxiv", "github"], reason: null, since });

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getCurrentUser.mockResolvedValue({ userId: "u1", profile: { topics: "" } });
  mocks.getTrendsForUser.mockResolvedValue({ mode: "live", as_of_week: "2026-11-09", sources_checked: 0, names_checked: 2, items: [] });
});
afterEach(() => {
  document.body.innerHTML = "";
});

// Isolation tests of the Trend radar page (server component; session and trend client faked).
describe("TrendsPage", () => {
  // Isolation test: the page shows the radar, the full ranking with links to each trend page, and the new names.
  // Why: this page is the trend model's home in the workspace; every listed name must lead to its own page.
  it("lists the ranking and the new names", async () => {
    mocks.getTrendList.mockImplementation(async (view: string) =>
      view === "lasting"
        ? { mode: "live", as_of_week: "2026-11-09", total: 2, items: [item("a1", "2026-09-28"), item("b2", null)] }
        : { mode: "live", as_of_week: "2026-11-09", total: 0, items: [] },
    );
    const view = within(await renderServer(<TrendsPage />));
    expect(view.getByText("trend radar placeholder")).toBeTruthy();
    expect(view.getByRole("link", { name: "A1" }).getAttribute("href")).toBe("/trends/a1");
    expect(view.getByText("Since Sep 28 · arXiv · GitHub")).toBeTruthy();
    expect(view.getByText("Data through Nov 8")).toBeTruthy();
    expect(view.getByText("No new names this week.")).toBeTruthy();
    expect(mocks.getTrendList).toHaveBeenCalledWith("lasting", 30);
  });

  // Isolation test: "For you" lists names found in the user's sources with where they were found and a draft link,
  // and without matches explains how to get some.
  // Why: this card connects the trend model to the user's own work; it must say why each name is there.
  it("shows the user's own trends", async () => {
    mocks.getTrendList.mockResolvedValue({ mode: "live", as_of_week: "2026-11-09", total: 0, items: [] });
    mocks.getTrendsForUser.mockResolvedValueOnce({
      mode: "live",
      as_of_week: "2026-11-09",
      sources_checked: 2,
      names_checked: 100,
      items: [{ ...item("a1", null), matches: [{ kind: "source", title: "Paper", material_id: "m1", count: 3 }] }],
    });
    let view = within(await renderServer(<TrendsPage />));
    expect(view.getByText("In Paper (3×)")).toBeTruthy();
    expect(view.getByText(/checked 2 sources against the top 100 names/)).toBeTruthy();
    expect(view.getByRole("link", { name: "Draft a post about A1" }).getAttribute("href")).toBe("/ideas?idea=Write%20a%20post%20about%20A1");
    document.body.innerHTML = "";

    view = within(await renderServer(<TrendsPage />));
    expect(view.getByText(/None of the ranked names appear in your sources yet/)).toBeTruthy();
    expect(view.getByRole("link", { name: "Add a paper or notes" }).getAttribute("href")).toBe("/library");
  });

  // Isolation test: a trend-service outage shows a plain message in each card instead of crashing the page.
  // Why: the trend API is a separate service; its outage must not take the workspace page down.
  it("survives a trend-service outage", async () => {
    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getTrendList.mockRejectedValue(new TrendsError("Trend service returned 503"));
    mocks.getTrendsForUser.mockRejectedValue(new TrendsError("Trend service returned 503"));
    const view = within(await renderServer(<TrendsPage />));
    expect(view.getAllByText("Trend suggestions are unavailable right now.")).toHaveLength(3);
    log.mockRestore();
  });
});

// Isolation tests of the For you card on its own (session and matching faked).
describe("ForYouCard", () => {
  // Isolation test: with seeAll, a card that shows fewer names than were matched links to the Trend radar page.
  // Why: the overview shows only the first few matches; the rest must stay one click away.
  it("links to all matches when it shows only some", async () => {
    const { ForYouCard } = await import("./for-you-card");
    const matched = (n: string) => ({ ...item(n, null), matches: [{ kind: "source", title: "Paper", material_id: "m1", count: 1 }] });
    mocks.getTrendsForUser.mockResolvedValueOnce({
      mode: "live",
      as_of_week: "2026-11-09",
      sources_checked: 1,
      names_checked: 100,
      items: [matched("a1"), matched("b2"), matched("c3")],
    });
    const view = within(await renderServer(<ForYouCard limit={2} seeAll />));
    expect(view.getAllByText("In Paper")).toHaveLength(2);
    expect(view.getByRole("link", { name: /See all 3 on Trend radar/ }).getAttribute("href")).toBe("/trends");
  });
});
