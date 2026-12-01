import { describe, expect, it } from "vitest";

import { liveQuery } from "./live-query";

// liveQuery(): turns a drafting request into a Bluesky search query. Unit tests.
describe("liveQuery", () => {
  /**
   * Unit test: liveQuery removes the instruction words and keeps the topic.
   * "Write a post about Qwen3-ASR" becomes "Qwen3-ASR", "Draft posts on Mamba-3." becomes "Mamba-3" (the
   * trailing full stop is dropped), and a lowercase "write about speech models" becomes "speech models".
   * Why: Bluesky search should look for the topic, not for the instruction words.
   */
  it("drops the instruction and keeps the topic", () => {
    expect(liveQuery("Write a post about Qwen3-ASR")).toBe("Qwen3-ASR");
    expect(liveQuery("Draft posts on Mamba-3.")).toBe("Mamba-3");
    expect(liveQuery("write about speech models")).toBe("speech models");
  });

  /**
   * Unit test: liveQuery only trims text that has no instruction.
   * "  Qwen3-ASR  " becomes "Qwen3-ASR", and a plain phrase such as "speech recognition benchmarks" is unchanged.
   * Why: a topic typed by the user must not be altered beyond removing stray spaces.
   */
  it("leaves other text alone", () => {
    expect(liveQuery("  Qwen3-ASR  ")).toBe("Qwen3-ASR");
    expect(liveQuery("speech recognition benchmarks")).toBe("speech recognition benchmarks");
  });

  /**
   * Unit test: liveQuery returns the original text when nothing is left after removing the instruction.
   * Input: "Write a post about" with no topic after it.
   * Why: an empty search query would return nothing, so the full text is used as the fallback.
   */
  it("falls back to the full text when nothing is left", () => {
    expect(liveQuery("Write a post about")).toBe("Write a post about");
  });
});
