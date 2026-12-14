// @vitest-environment jsdom
import { within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { renderServer } from "@/test/render-server";
import type { TrendDetail } from "@/lib/trends-contract";

const mocks = vi.hoisted(() => ({ getCurrentUser: vi.fn(), getTrendDetail: vi.fn(), notFound: vi.fn() }));
vi.mock("@/lib/dal", () => ({ getCurrentUser: mocks.getCurrentUser }));
vi.mock("@/lib/trends", async () => {
  const { TrendsError } = await vi.importActual<typeof import("@/lib/trends")>("@/lib/trends");
  return { TrendsError, getTrendDetail: mocks.getTrendDetail };
});
vi.mock("next/navigation", () => ({ notFound: mocks.notFound }));
vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

const { default: TrendPage } = await import("./page");
const { TrendsError } = await import("@/lib/trends");

/** A trend page payload: two active platforms over 8 weeks, one raising and one lowering reason. */
function detail(overrides: Partial<TrendDetail> = {}): TrendDetail {
  return {
    mode: "live",
    name: "qwen3-asr",
    display: "Qwen3-ASR",
    as_of_week: "2026-11-09",
    score: 0.85,
    source: "huggingface",
    detected_week: "2026-09-28",
    sources_last_4_weeks: ["arxiv", "huggingface"],
    reasons: [
      { label: "has appeared on many sources", effect: "raises", contribution: 0.6 },
      { label: "name is an acronym", effect: "lowers", contribution: -0.1 },
    ],
    detections: [{ source: "huggingface", detected_week: "2026-09-28", score: 0.85 }],
    weeks: ["2026-09-21", "2026-09-28", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26", "2026-11-02", "2026-11-09"],
    series: { arxiv: [0, 1, 0, 1, 1, 1, 1, 1], huggingface: [1, 1, 1, 1, 2, 2, 2, 2] },
    ...overrides,
  };
}

const page = (name: string) => <TrendPage params={Promise.resolve({ name })} />;

beforeEach(() => {
  vi.clearAllMocks();
  mocks.getCurrentUser.mockResolvedValue({ userId: "u1" });
  mocks.notFound.mockImplementation(() => {
    throw new Error("NEXT_NOT_FOUND");
  });
});
afterEach(() => {
  document.body.innerHTML = "";
});

// Isolation tests of the trend page (server component; session and trend client faked).
describe("TrendPage", () => {
  // Isolation test: the page shows the name, when it surfaced, the score, mentions and momentum, a line per active
  // platform, the model's reasons with their direction, and a link that starts a post about it.
  // Why: this page is where the trend model explains itself; each part must come from the trend API's answer.
  it("explains one trending name", async () => {
    mocks.getTrendDetail.mockResolvedValue(detail());
    const view = within(await renderServer(page("qwen3-asr")));
    expect(mocks.getCurrentUser).toHaveBeenCalled();
    expect(mocks.getTrendDetail).toHaveBeenCalledWith("qwen3-asr");
    expect(view.getByRole("heading", { level: 1 }).textContent).toBe("Qwen3-ASR");
    expect(view.getByText("First surfaced on Hugging Face in the week of Sep 28–Oct 4.")).toBeTruthy();
    expect(view.getAllByText("0.85").length).toBe(2); // score tile + detections list
    expect(view.getByText("12")).toBeTruthy(); // last 4 weeks: arXiv 4 + Hugging Face 8
    expect(view.getByText("2.0×")).toBeTruthy(); // 12 vs 6 in the 4 weeks before
    expect(view.getByRole("img", { name: "arXiv, Hugging Face: Mentions per week by week" })).toBeTruthy();
    expect(view.getByText("has appeared on many sources").closest("li")!.textContent).toContain("Raises the score");
    expect(view.getByText("name is an acronym").closest("li")!.textContent).toContain("Lowers the score");
    expect(view.getByRole("link", { name: /Draft a post about it/ }).getAttribute("href")).toBe(
      "/ideas?idea=Write%20a%20post%20about%20Qwen3-ASR",
    );
  });

  // Isolation test: an unknown name calls notFound, and a trend-service outage shows a plain message.
  // Why: bad links must give the 404 page, and outages must not crash the page or leak service details.
  it("handles unknown names and outages", async () => {
    mocks.getTrendDetail.mockResolvedValueOnce(null);
    await renderServer(page("nope")).catch(() => null);
    expect(mocks.notFound).toHaveBeenCalled();
    document.body.innerHTML = "";

    const log = vi.spyOn(console, "error").mockImplementation(() => {});
    mocks.getTrendDetail.mockRejectedValueOnce(new TrendsError("Trend service returned 500"));
    const view = within(await renderServer(page("x")));
    expect(view.getByText("Trend suggestions are unavailable right now.")).toBeTruthy();
    log.mockRestore();
  });
});
