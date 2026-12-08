import { describe, expect, it } from "vitest";

import { momentum, momentumText } from "./trend-format";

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
