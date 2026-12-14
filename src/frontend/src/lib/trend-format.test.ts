import { describe, expect, it } from "vitest";

import { dataThroughLabel, momentum, momentumText, weekRangeLabel } from "./trend-format";

// momentum(): how a name's weekly mentions moved (last 4 weeks vs the 4 before). Unit tests.
describe("momentum", () => {
  // Unit test: momentum divides the last 4 weeks by the 4 before, says "new" after a silent period, and returns null
  // with too few weeks or no mentions; momentumText formats each case.
  // Why: the radar and the trend page show this number as the short "is it rising" signal.
  it("compares the last 4 weeks with the 4 before", () => {
    expect(momentum([1, 1, 1, 1, 2, 2, 2, 2])).toBe(2);
    expect(momentumText([1, 1, 1, 1, 2, 2, 2, 2])).toBe("2.0×");
    expect(momentum([0, 0, 0, 0, 0, 1, 0, 0])).toBe("new");
    expect(momentumText([0, 0, 0, 0, 0, 1, 0, 0])).toBe("New");
    expect(momentum([0, 0, 0, 0, 0, 0, 0, 0])).toBeNull();
    expect(momentum([1, 2, 3])).toBeNull();
    expect(momentumText([1, 2, 3])).toBe("—");
  });
});

// Week and data-end labels for the trend charts and badges. Unit tests.
describe("week labels", () => {
  // Unit test: weekRangeLabel turns a week's Monday into its Monday-to-Sunday range, across a month end too, and
  // dataThroughLabel turns as_of_week into the Sunday before it; non-dates pass through unchanged.
  // Why: the trend data counts whole weeks; a bare Monday ("Nov 16") and "as of Nov 23" both suggested other end
  // dates than the real one (Nov 22).
  it("shows whole weeks and the last day with data", () => {
    expect(weekRangeLabel("2026-11-16")).toBe("Nov 16–22");
    expect(weekRangeLabel("2026-11-30")).toBe("Nov 30–Dec 6");
    expect(weekRangeLabel("2026-12-28")).toBe("Dec 28–Jan 3");
    expect(dataThroughLabel("2026-11-23")).toBe("Nov 22");
    expect(dataThroughLabel("2026-12-01")).toBe("Nov 30");
    expect(weekRangeLabel("demo")).toBe("demo");
    expect(dataThroughLabel("demo")).toBe("demo");
  });
});
