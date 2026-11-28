import { describe, expect, it } from "vitest";

import { liveQuery } from "./live-query";

describe("liveQuery", () => {
  it("drops the instruction and keeps the topic", () => {
    expect(liveQuery("Write a post about Qwen3-ASR")).toBe("Qwen3-ASR");
    expect(liveQuery("Draft posts on Mamba-3.")).toBe("Mamba-3");
    expect(liveQuery("write about speech models")).toBe("speech models");
  });

  it("leaves other text alone", () => {
    expect(liveQuery("  Qwen3-ASR  ")).toBe("Qwen3-ASR");
    expect(liveQuery("speech recognition benchmarks")).toBe("speech recognition benchmarks");
  });

  it("falls back to the full text when nothing is left", () => {
    expect(liveQuery("Write a post about")).toBe("Write a post about");
  });
});
