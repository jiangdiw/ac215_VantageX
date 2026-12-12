// @vitest-environment jsdom
import { within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { CurrentUser } from "@/lib/dal";
import { renderServer } from "@/test/render-server";
import type { Material } from "@/lib/materials-contract";
import type { DraftRunSummary, UsageStats } from "@/lib/runs";

import OverviewPage from "./page";

const mocks = vi.hoisted(() => ({
  getCurrentUser: vi.fn(),
  listMaterials: vi.fn(),
  listDraftRuns: vi.fn(),
  usageStats: vi.fn(),
  countPublishedPosts: vi.fn(),
}));
vi.mock("@/lib/dal", () => ({ getCurrentUser: mocks.getCurrentUser }));
vi.mock("@/lib/materials", () => ({ listMaterials: mocks.listMaterials }));
vi.mock("@/lib/bluesky-store", () => ({ countPublishedPosts: mocks.countPublishedPosts }));
vi.mock("@/lib/runs", () => ({ listDraftRuns: mocks.listDraftRuns, usageStats: mocks.usageStats }));
// The trend radar is a client component with its own tests (trend-radar.test.tsx); here it is a placeholder.
vi.mock("./trend-radar", () => ({ TrendRadar: () => "trend radar placeholder" }));
// "For you" has its own tests (trends/page.test.tsx); here it only has to be placed with its overview settings.
vi.mock("../trends/for-you-card", () => ({
  ForYouCard: ({ limit, seeAll }: { limit: number; seeAll?: boolean }) => `for you placeholder ${limit} ${seeAll}`,
}));
vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

const USER: CurrentUser = {
  userId: "u1",
  name: "Ada Lovelace",
  email: "ada@example.com",
  isDemo: false,
  profile: { displayName: "", xHandle: "", niche: "ai_ml_research", topics: "", updatedAt: null },
};

const SOURCE: Material = {
  material_id: "m1",
  title: "Judge paper",
  permission: "publishable",
  source: "judge.pdf",
  chars: 1000,
  kind: "pdf",
  pages: 3,
  url: null,
  truncated: false,
  added_at: null,
};

/** Usage counters as runs.usageStats returns them. */
function stats(overrides: Partial<UsageStats> = {}): UsageStats {
  return { ideasChecked: 0, draftRuns: 0, draftsWritten: 0, avgKnn: null, ...overrides };
}

/** The value text of the stat tile whose label is `label`. */
function tile(view: ReturnType<typeof within>, label: string): string {
  return view.getByText(label).closest("section")!.querySelector(".text-\\[28px\\]")!.textContent!;
}

beforeEach(() => {
  vi.clearAllMocks();
  // Only Date is faked so the greeting is deterministic; React's scheduler keeps real timers.
  vi.useFakeTimers({ toFake: ["Date"] });
  mocks.getCurrentUser.mockResolvedValue(USER);
  mocks.countPublishedPosts.mockResolvedValue(0);
});
afterEach(() => {
  vi.useRealTimers();
  document.body.innerHTML = "";
});

// Isolation tests of the overview dashboard (server component; session, sources and draft runs are faked).
describe("OverviewPage", () => {
  // Isolation test: a new user sees a morning greeting with their first name, empty counters, 0/5 onboarding
  // steps, no recent drafts, the format chart labeled with its snapshot, the trend radar, "For you", and "Your niche" from the
  // profile (field from the stored niche, a link to add topics) and the peer snapshot.
  // Why: the dashboard is the landing page; a first-time user must get a clear path to the first steps.
  it("guides a new user", async () => {
    vi.setSystemTime(new Date("2026-12-01T14:00:00Z")); // 9:00 in New York
    mocks.usageStats.mockResolvedValue(stats());
    mocks.listMaterials.mockResolvedValue([]);
    mocks.listDraftRuns.mockResolvedValue([]);
    const view = within(await renderServer(<OverviewPage />));

    expect(view.getByRole("heading", { level: 1 }).textContent).toBe("Good morning, Ada");
    expect(tile(view, "Sources")).toBe("0");
    expect(view.getByText("0 publishable")).toBeTruthy();
    expect(tile(view, "Idea resonance")).toBe("—");
    expect(view.getByText("0/5")).toBeTruthy();
    expect(view.getByRole("link", { name: "Add a paper or notes" }).getAttribute("href")).toBe("/library");
    expect(view.getByText(/No drafts yet\./)).toBeTruthy();
    expect(view.queryByText("Live data")).toBeNull();
    // Without BACKEND_URL the format card and "Your niche" show the bundled demo stats, labelled as demo data.
    expect(view.getAllByText("Demo data")).toHaveLength(2);
    expect(view.getByText("AI / ML research")).toBeTruthy();
    expect(view.getByRole("link", { name: "Add topics" }).getAttribute("href")).toBe("/account");
    expect(view.getByText("Peer accounts").nextElementSibling!.textContent).toBe("54");
    expect(view.queryByText("Sample data")).toBeNull();
    expect(view.getByText("trend radar placeholder")).toBeTruthy();
    expect(view.getByText("for you placeholder 4 true")).toBeTruthy();
  });

  // Isolation test: an active user sees counts, the resonance as a ratio, completed steps struck through, and the
  // recent draft runs linking back to the studio, greeted by display name in the afternoon.
  // Why: these numbers summarize the user's progress; the resonance is stored as a log ratio and must be shown as ×.
  it("summarizes an active user's work", async () => {
    vi.setSystemTime(new Date("2026-12-01T20:00:00Z")); // 15:00 in New York
    mocks.getCurrentUser.mockResolvedValue({ ...USER, profile: { ...USER.profile, displayName: "Countess Ada", topics: "LLM evaluation" } });
    mocks.usageStats.mockResolvedValue(stats({ ideasChecked: 4, draftRuns: 1, draftsWritten: 3, avgKnn: Math.log(1.25) }));
    mocks.listMaterials.mockResolvedValue([SOURCE, { ...SOURCE, material_id: "m2", permission: "internal" }]);
    const runs: DraftRunSummary[] = [
      { id: "r7", idea: "Judges disagree on code review", drafts: 3, createdAt: "2026-11-30T10:00:00Z", model: "claude-opus-5-5", mode: "grounded" },
      { id: "r8", idea: "Second idea", drafts: 2, createdAt: "2026-11-29T10:00:00Z", model: null, mode: "grounded" },
    ];
    mocks.listDraftRuns.mockResolvedValue(runs);
    const view = within(await renderServer(<OverviewPage />));

    expect(view.getByRole("heading", { level: 1 }).textContent).toBe("Good afternoon, Countess");
    expect(tile(view, "Sources")).toBe("2");
    expect(view.getByText("1 publishable")).toBeTruthy();
    expect(tile(view, "Ideas checked")).toBe("4");
    expect(tile(view, "Drafts written")).toBe("3");
    expect(view.getByText("1 draft run")).toBeTruthy();
    expect(tile(view, "Idea resonance")).toBe("1.25×");
    expect(view.getByText("4/5")).toBeTruthy();
    expect(view.getByText("Set your topics").className).toContain("line-through");
    const recent = view.getByRole("link", { name: /Judges disagree on code review/ });
    expect(recent.getAttribute("href")).toBe("/ideas?run=r7");
    expect(recent.textContent).toContain("3 drafts · Nov 30 · claude-opus-5-5");
    expect(view.getByRole("link", { name: /Second idea/ }).textContent).not.toContain("·  ·");
    expect(mocks.listDraftRuns).toHaveBeenCalledWith("u1", 5);
  });

  // Isolation test: when the source library cannot be read, the Sources tile shows "—" and "Unavailable" while
  // the rest of the page still renders, with an evening greeting and plural draft runs.
  // Why: a database hiccup in one widget must not take down the whole dashboard.
  it("degrades when sources are unavailable", async () => {
    vi.setSystemTime(new Date("2026-12-02T01:00:00Z")); // 20:00 in New York
    mocks.usageStats.mockResolvedValue(stats({ draftRuns: 2, draftsWritten: 6 }));
    mocks.listMaterials.mockRejectedValue(new Error("db down"));
    mocks.listDraftRuns.mockResolvedValue([]);
    const view = within(await renderServer(<OverviewPage />));

    expect(view.getByRole("heading", { level: 1 }).textContent).toBe("Good evening, Ada");
    expect(tile(view, "Sources")).toBe("—");
    expect(view.getByText("Unavailable")).toBeTruthy();
    expect(view.getByText("2 draft runs")).toBeTruthy();
    expect(view.getByText("1/5")).toBeTruthy();
  });
});
