/**
 * The Bluesky search box takes a topic, not an instruction: "Write a post about Qwen3-ASR" searches for
 * "Qwen3-ASR". Falls back to the full text when nothing is left after removing the instruction.
 */
export function liveQuery(text: string): string {
  const topic = text
    .trim()
    .replace(/^(write|draft|create|make)\s+(an?\s+)?(post|posts|thread|tweet)?\s*(about|on)\s+/i, "")
    .replace(/[.!?]+$/, "")
    .trim();
  return topic || text.trim();
}
