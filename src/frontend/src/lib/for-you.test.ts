import { beforeEach, describe, expect, it, vi } from "vitest";

const mocks = vi.hoisted(() => ({ allSourceTexts: vi.fn(), getTrendList: vi.fn() }));
vi.mock("server-only", () => ({}));
vi.mock("./materials", () => ({ allSourceTexts: mocks.allSourceTexts }));
vi.mock("./trends", () => ({ getTrendList: mocks.getTrendList }));

const { FOR_YOU_POOL, getTrendsForUser } = await import("./for-you");

beforeEach(() => vi.clearAllMocks());

// getTrendsForUser(): the user's own trends for "For you" (sources and trend list faked). Isolation tests.
describe("getTrendsForUser", () => {
  // Isolation test: getTrendsForUser checks the user's sources and topics against the top FOR_YOU_POOL ranked names
  // and returns only the matched ones, with the counts of what was compared.
  // Why: the card states how many sources and names were checked, so an empty result is not mistaken for an error.
  it("matches the ranked names against the user's sources and topics", async () => {
    mocks.getTrendList.mockResolvedValue({
      mode: "live",
      as_of_week: "2026-11-09",
      total: 2,
      items: [
        { name: "alphaone", display: "AlphaOne", score: 0.9, sources: [], reason: null, since: null },
        { name: "betatwo", display: "BetaTwo", score: 0.8, sources: [], reason: null, since: null },
      ],
    });
    mocks.allSourceTexts.mockResolvedValue([{ material_id: "m1", title: "Paper", text: "We use BetaTwo." }]);
    const out = await getTrendsForUser("u1", "alphaone");
    expect(mocks.getTrendList).toHaveBeenCalledWith("lasting", FOR_YOU_POOL);
    expect(mocks.allSourceTexts).toHaveBeenCalledWith("u1");
    expect([out.sources_checked, out.names_checked]).toEqual([1, 2]);
    expect(out.items.map((i) => [i.name, i.matches[0].title])).toEqual([
      ["alphaone", "Your topics"],
      ["betatwo", "Paper"],
    ]);
  });
});
