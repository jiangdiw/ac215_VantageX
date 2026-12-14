// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { draftHref, trendHref, weekLabel } from "@/lib/trend-format";
import type { TrendRadar as Radar } from "@/lib/trends-contract";

import { TrendRadar } from "./trend-radar";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

beforeAll(() => {
  // LineChart measures its container; jsdom has no ResizeObserver.
  vi.stubGlobal("ResizeObserver", class { observe() {} disconnect() {} });
});
afterEach(() => {
  cleanup();
});

/** A radar as GET /api/trends/radar returns it: two charted names and one without counts. */
function radar(source: Radar["source"] = "all", mode: Radar["mode"] = "live"): Radar {
  return {
    mode,
    as_of_week: "2026-11-09",
    source,
    weeks: ["2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09"],
    items: [
      { name: "qwen3-asr", display: "Qwen3-ASR", score: 0.85, sources: ["arxiv", "github"], reason: "has appeared on many sources", values: [1, 1, 1, 1, 2, 2, 4, 4], since: "2026-09-28" },
      { name: "tabzoo", display: "TabZoo", score: 0.6, sources: ["huggingface"], reason: null, values: [0, 0, 0, 0, 0, 2, 3, 1], since: null },
      { name: "wmt26", display: "WMT26", score: 0.4, sources: [], reason: null, values: null, since: null },
    ],
  };
}

/** Stub fetch: each call answers with `respond(url)`. */
function stubFetch(respond: (url: string) => { status: number; body: unknown }) {
  const fetchMock = vi.fn(async (url: string) => {
    const { status, body } = respond(url);
    return { ok: status < 400, status, json: async () => body };
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

// Unit tests of the radar's small formatting helpers.
describe("trend radar helpers", () => {
  // Unit test: week Mondays become short month-day labels; the studio and trend-page links carry the name.
  // Why: chart labels must match the week the trend API reports, and links must open the right name.
  it("formats weeks and links", () => {
    expect(weekLabel("2026-09-21")).toBe("Sep 21");
    expect(draftHref("Qwen3.8")).toBe("/ideas?idea=Write%20a%20post%20about%20Qwen3.8");
    expect(trendHref("qwen3.8")).toBe("/trends/qwen3.8");
  });
});

// Isolation tests of TrendRadar with GET /api/trends/radar faked.
describe("TrendRadar", () => {
  // Isolation test: the radar lists ranked names with short facts (since, momentum) and scores, draws lines for names
  // with counts, and links each name to its trend page and to the studio.
  // Why: the overview shows short facts only; the model's reasons live on the trend page, which must be one click away.
  it("shows ranked names, a chart and links", async () => {
    stubFetch(() => ({ status: 200, body: radar() }));
    render(<TrendRadar />);
    await screen.findByText("Since Sep 28 · 3.0× mentions vs the 4 weeks before");
    expect(screen.getByText("New in the last 4 weeks")).toBeTruthy();
    expect(screen.getByText("Open for details")).toBeTruthy();
    expect(screen.queryByText(/Ranked high because/)).toBeNull();
    expect(screen.getByRole("link", { name: "Qwen3-ASR" }).getAttribute("href")).toBe("/trends/qwen3-asr");
    expect(screen.getByText("Data through Nov 8")).toBeTruthy();
    expect(screen.getByRole("img", { name: "Qwen3-ASR, TabZoo: Mentions per week by week" })).toBeTruthy();
    expect(screen.getByText("arXiv · GitHub")).toBeTruthy();
    expect(screen.getByText("0.85").getAttribute("title")).toMatch(/not a probability/);
    expect(screen.getByText("Trend score")).toBeTruthy(); // column header over the scores
    expect(screen.getByRole("link", { name: "Draft a post about WMT26" }).getAttribute("href")).toBe(draftHref("WMT26"));
  });

  // Isolation test: picking a platform refetches with ?source= and marks that tab selected.
  // Why: users compare what is rising on each platform; the picker must drive the data.
  it("switches platform", async () => {
    const fetchMock = stubFetch((url) => ({ status: 200, body: radar(url.endsWith("github") ? "github" : "all") }));
    render(<TrendRadar />);
    await screen.findByText("Open for details");
    fireEvent.click(screen.getByRole("tab", { name: "GitHub" }));
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith("/api/trends/radar?source=github"));
    expect(screen.getByRole("tab", { name: "GitHub" }).getAttribute("aria-selected")).toBe("true");
    await screen.findByRole("img", { name: /GitHub mentions per week/ });
  });

  // Isolation test: demo data is labeled, an empty platform says so, and an outage shows a message instead of the chart.
  // Why: users must never mistake demo numbers for real ones, and a trend-service failure must not break the overview.
  it("labels demo data and handles empty and failed loads", async () => {
    stubFetch(() => ({ status: 200, body: radar("all", "demo") }));
    render(<TrendRadar />);
    await screen.findByText("Demo data");
    cleanup();

    stubFetch(() => ({ status: 200, body: { ...radar("hackernews"), items: [] } }));
    render(<TrendRadar />);
    await screen.findByText("No ranked names surfaced on Hacker News recently.");
    cleanup();

    stubFetch(() => ({ status: 502, body: { error: "x" } }));
    render(<TrendRadar />);
    await screen.findByText("Trend data is unavailable right now. Try again later.");
  });
});
