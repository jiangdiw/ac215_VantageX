import { describe, expect, it } from "vitest";

import { countName, matchSummary, matchTrends, namePattern } from "./trend-match";

// Keyword matching of trend names in the user's own text. Unit tests (synthetic text only).
describe("trend matching", () => {
  // Unit test: a name matches common spellings (case, dots, dashes, spaces) but not inside a longer word or version.
  // Why: people write "Qwen3.8", "qwen3-8" or "Qwen3 8"; "Qwen3.85" or "SuperQwen3.8" is a different name.
  it("matches spellings of a name, not longer words", () => {
    expect(countName("We tried Qwen3.8, then qwen3-8 and QWEN3 8.", ["Qwen3.8"])).toBe(3);
    expect(countName("SuperQwen3.8 and Qwen3.85 are other things.", ["Qwen3.8"])).toBe(0);
    expect(countName("Mamba-3 beats mamba3.", ["Mamba-3", "mamba3"])).toBe(2);
  });

  // Unit test: names with fewer than 3 letters and digits get no pattern, so they never match.
  // Why: short names like "S1" or "2.x" occur by chance in almost any paper.
  it("skips names that are too short", () => {
    expect(namePattern("S1")).toBeNull();
    expect(namePattern("2.x")).toBeNull();
    expect(countName("Section S1 covers v2.x.", ["S1", "2.x"])).toBe(0);
    expect(namePattern("k3s")).not.toBeNull();
  });

  // Unit test: matchTrends keeps trends found in sources or topics, records where and how often, and ranks names
  // found in more places first, keeping the model's order on ties.
  // Why: "For you" must show the user why a trend is theirs, and broader matches are stronger signals.
  it("ranks matched trends and says where they were found", () => {
    const trends = [
      { name: "a-one", display: "AlphaOne" },
      { name: "beta-two", display: "BetaTwo" },
      { name: "gamma", display: "Gamma9" },
      { name: "delta", display: "DeltaX" },
    ];
    const sources = [
      { material_id: "m1", title: "Paper", text: "AlphaOne and BetaTwo. BetaTwo again." },
      { material_id: "m2", title: "Notes on BetaTwo", text: "Nothing else here." },
    ];
    const out = matchTrends(trends, sources, "gamma9, robotics");
    expect(out.map((t) => t.name)).toEqual(["beta-two", "a-one", "gamma"]);
    expect(out[0].matches).toEqual([
      { kind: "source", title: "Paper", material_id: "m1", count: 2 },
      { kind: "source", title: "Notes on BetaTwo", material_id: "m2", count: 1 },
    ]);
    expect(out[2].matches).toEqual([{ kind: "topics", title: "Your topics", material_id: null, count: 1 }]);
    expect(matchSummary(out[0].matches)).toBe("Paper (2×), Notes on BetaTwo");
  });
});
