// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DivergingBars, LineChart, spreadLabels, type FormatRow } from "./charts";

const ROWS: FormatRow[] = [
  { format: "Video or GIF", posts: 214, median_ratio: 1.93, share_above: 0.706 },
  { format: "Link card", posts: 300, median_ratio: 0.8, share_above: 0.41 },
  { format: "Thread", posts: 50, median_ratio: 4, share_above: 0.9 },
];

const LABELS = ["W1", "W2", "W3", "W4", "W5", "W6", "W7", "W8"];
const SERIES = [
  { name: "Agents", values: [18, 21, 24, 23, 29, 33, 38, 41] },
  { name: "Evals", values: [22, 20, 23, 26, 25, 27, 26, 30] },
];

/** The ResizeObserver callbacks LineChart registered, so a test can simulate a container resize. */
let observers: Array<(entries: Array<{ contentRect: { width: number } }>) => void> = [];

beforeEach(() => {
  observers = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      /** Records the callback so the test can fire it. */
      constructor(cb: (entries: Array<{ contentRect: { width: number } }>) => void) {
        observers.push(cb);
      }
      /** No-op: jsdom has no layout. */
      observe() {}
      /** No-op: nothing to release. */
      disconnect() {}
    },
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

// Unit tests of the hand-written charts (DivergingBars, LineChart) rendered in jsdom with in-memory data.
describe("DivergingBars", () => {
  // Unit test: each format gets a bar labelled with its ratio, bars above 1x go right in blue and below 1x go left.
  // Why: the overview's "what resonates" chart must show direction and size correctly, including clamped outliers.
  it("draws bars on both sides of 1x and labels the ratios", () => {
    const { container } = render(<DivergingBars rows={ROWS} />);
    expect(screen.getAllByText("1.93×").length).toBe(2); // bar label + accessible table
    expect(screen.getAllByText("0.80×").length).toBe(2);
    const bars = container.querySelectorAll<HTMLElement>("span.h-3\\.5");
    expect(bars[0].style.left).toBe("50%");
    expect(bars[1].style.left).not.toBe("50%");
    expect(bars[2].style.width).toBe("50%"); // 4x is clamped to the 2x edge
  });

  // Unit test: the screen-reader table lists posts and the share above usual as a percentage.
  // Why: the bars are aria-hidden, so the table is the only accessible version of the data.
  it("has an accessible data table", () => {
    render(<DivergingBars rows={ROWS} />);
    expect(screen.getByText("Median engagement vs the author's usual, by post format")).toBeTruthy();
    expect(screen.getByText("71%")).toBeTruthy();
    expect(screen.getByText("214")).toBeTruthy();
  });

  // Unit test: hovering a row shows a tooltip with the median, post count and share above usual; leaving hides it.
  // Why: the exact numbers behind a bar are only visible on hover.
  it("shows a tooltip on hover", () => {
    render(<DivergingBars rows={ROWS} />);
    const row = screen.getAllByText("Video or GIF")[0].parentElement!;
    fireEvent.mouseEnter(row);
    expect(screen.getByText(/214 posts · 71% above usual/)).toBeTruthy();
    fireEvent.mouseLeave(row);
    expect(screen.queryByText(/214 posts · 71% above usual/)).toBeNull();
  });
});

// Unit tests of LineChart (ResizeObserver and element geometry are faked).
describe("LineChart", () => {
  // Unit test: renders a labelled SVG with a legend, y-axis ticks rounded up to tens, and an accessible table.
  // Why: the topic momentum chart must be readable by screen readers and keep a sensible axis.
  it("renders legend, axis and accessible table", () => {
    render(<LineChart labels={LABELS} series={SERIES} unit="Posts per week" />);
    expect(screen.getByRole("img", { name: "Agents, Evals: Posts per week by week" })).toBeTruthy();
    expect(screen.getByText("50")).toBeTruthy(); // top tick = ceil(41 / 10) * 10
    expect(screen.getByText("Posts per week by week")).toBeTruthy();
    expect(screen.getAllByText("Agents").length).toBeGreaterThanOrEqual(3); // legend, end label, table header
  });

  // Unit test: line-end labels of lines that end close together are pushed apart, keep their order, and stay
  // inside the plot.
  // Why: on the trend radar several names often end near zero, and their labels were printed on top of each other.
  it("spreads line-end labels that would overlap", () => {
    expect(spreadLabels([100, 102, 104], 12, 0, 200)).toEqual([100, 112, 124]);
    expect(spreadLabels([104, 100], 12, 0, 200)).toEqual([112, 100]);
    expect(spreadLabels([198, 199, 200], 12, 0, 200)).toEqual([176, 188, 200]);
    expect(spreadLabels([20, 150], 12, 0, 200)).toEqual([20, 150]);
  });

  // Unit test: series that are all zero still draw, with a 0-10 axis instead of a 0-0 one.
  // Why: the trend radar can show a platform where a name had no mentions; dividing by a zero axis would give NaN paths.
  it("keeps a 0-10 axis for all-zero series", () => {
    const { container } = render(<LineChart labels={LABELS} series={[{ name: "Quiet", values: LABELS.map(() => 0) }]} unit="Mentions" />);
    expect(screen.getByText("10")).toBeTruthy();
    expect(container.innerHTML).not.toContain("NaN");
  });

  // Unit test: a container resize redraws the SVG at the new width, but never narrower than 300 px.
  // Why: the chart draws at real pixel width so text stays legible on phones.
  it("follows the container width with a minimum", () => {
    render(<LineChart labels={LABELS} series={SERIES} unit="Posts" />);
    const svg = screen.getByRole("img");
    act(() => observers[0]([{ contentRect: { width: 812.4 } }]));
    expect(svg.getAttribute("width")).toBe("812");
    act(() => observers[0]([{ contentRect: { width: 120 } }]));
    expect(svg.getAttribute("width")).toBe("300");
  });

  // Unit test: moving the pointer over a week shows a crosshair tooltip with that week's values; moving outside or
  // leaving hides it.
  // Why: the per-week numbers are only readable through this tooltip.
  it("shows the hovered week's values", () => {
    const { container } = render(<LineChart labels={LABELS} series={SERIES} unit="Posts" />);
    const svg = screen.getByRole("img");
    svg.getBoundingClientRect = () => ({ left: 0, width: 640, top: 0, height: 210, right: 640, bottom: 210, x: 0, y: 0, toJSON: () => ({}) });
    // Default width 640, plot area 32..544 px, 8 labels: week index 3 sits at 32 + 3 * 512 / 7 px.
    fireEvent.mouseMove(svg, { clientX: 32 + (3 * 512) / 7 });
    // Axis labels are counted back from the newest week (W8, W6, W4, W2), so W4 has one and W1 has none.
    expect(screen.getAllByText("W4").length).toBe(3); // axis label, tooltip, table
    const tip = container.querySelector("div.pointer-events-none")!;
    expect(tip.textContent).toBe("W4Agents23Evals26");
    expect(container.querySelectorAll("circle")).toHaveLength(2); // one marker per series
    fireEvent.mouseMove(svg, { clientX: 639 });
    expect(screen.getAllByText("W4").length).toBe(2);
    fireEvent.mouseMove(svg, { clientX: 32 });
    expect(screen.getAllByText("W1").length).toBe(2); // tooltip, table
    fireEvent.mouseLeave(svg);
    expect(screen.getAllByText("W1").length).toBe(1);
  });
});
