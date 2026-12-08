// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftResponse } from "@/lib/drafts-contract";
import type { RetrievedPost } from "@/lib/retrieval-contract";

import { DraftResults, quote } from "./drafts";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

/** A peer post the drafts can reference as a format model. */
const PEER: RetrievedPost = {
  post_id: "p1",
  author: "alice",
  author_followers: 10,
  created_at: "2026-11-20T00:00:00Z",
  text: "Peer post",
  similarity: 0.9,
  y: Math.log(3),
  likes: 5,
  reposts: 1,
  replies: 0,
  quotes: 0,
  url: null,
  media: [],
  quoted: null,
};

/** A draft response with two drafts: one citing a source and a peer post, one citing nothing known. */
function makeResponse(over: Partial<DraftResponse> = {}): DraftResponse {
  return {
    mode: "live",
    model: "claude-test",
    data_version: "v1",
    drafts: [
      {
        id: "d1",
        text: "Draft one text",
        rationale: "Leads with the result.",
        evidence_post_ids: ["p1", "gone"],
        evidence_source_ids: ["m1", "missing"],
        score: null,
      },
      { id: "d2", text: "Draft two text", rationale: "Asks a question.", evidence_post_ids: ["gone"], evidence_source_ids: [], score: null },
    ],
    evidence: { posts: [PEER], sources: [{ material_id: "m1", title: "Judges paper", chars: 1000 }] },
    sources_cut: [],
    ...over,
  };
}

/** Install a fake navigator.clipboard whose writeText is the given mock. */
function setClipboard(writeText: (t: string) => Promise<void>) {
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
}

// Unit tests of quote (the curly-quoted, shortened idea shown in headings).
describe("quote", () => {
  // Unit test: whitespace is collapsed and text over the limit is cut with an ellipsis inside curly quotes.
  // Why: long ideas would otherwise break the one-line headings that echo them.
  it("collapses whitespace and truncates", () => {
    expect(quote("  a\n  b  ")).toBe("“a b”");
    expect(quote("abcdefghij", 5)).toBe("“abcd…”");
    expect(quote("abcde", 5)).toBe("“abcde”");
  });
});

// Unit tests of DraftResults (draft cards rendered alone from an in-memory response).
describe("DraftResults", () => {
  // Unit test: drafts show letters, text, rationale, model badge, the "Facts from <source>" chip and the peer post chip.
  // Why: users must see which of their sources each draft relies on and which peer post shaped its format.
  it("shows drafts with their evidence", () => {
    render(<DraftResults idea="LLM judges disagree" res={makeResponse()} posts={new Map([["p1", PEER]])} />);
    expect(screen.getByText("for “LLM judges disagree”")).toBeTruthy();
    expect(screen.getByText("claude-test")).toBeTruthy();
    expect(screen.queryByText("Demo data")).toBeNull();
    expect(screen.getByText("Saved to your history.")).toBeTruthy();
    expect(screen.getByText(/2 new posts in different angles/).textContent).toContain("and 1 source you added");
    expect(screen.getByText("A")).toBeTruthy();
    expect(screen.getByText("B")).toBeTruthy();
    expect(screen.getByText("Draft one text")).toBeTruthy();
    expect(screen.getByText("Leads with the result.")).toBeTruthy();
    expect(screen.getAllByText("Facts from")).toHaveLength(1);
    expect(screen.getByText("Judges paper")).toBeTruthy();
    expect(screen.getAllByText("Format modeled on")).toHaveLength(1);
    const chip = screen.getByText(/@alice · 3\.0× author's usual/);
    expect(chip.closest("a")?.getAttribute("href")).toBe("#post-p1");
  });

  // Unit test: a demo run reopened from history with no model, several sources and shortened sources shows those notes.
  // Why: users must know when output is synthetic, reopened, or built from cut source text.
  it("shows demo, history and shortened-source notes", () => {
    const res = makeResponse({
      mode: "demo",
      model: null,
      evidence: {
        posts: [],
        sources: [
          { material_id: "m1", title: "A", chars: 1 },
          { material_id: "m2", title: "B", chars: 1 },
        ],
      },
      sources_cut: ["First long source"],
    });
    render(<DraftResults idea="idea" res={res} posts={new Map()} savedAt="2026-11-30T12:00:00Z" />);
    expect(screen.getByText("Mock generator")).toBeTruthy();
    expect(screen.getByText("Demo data")).toBeTruthy();
    expect(screen.getByText(/Reopened from your history/)).toBeTruthy();
    expect(screen.getByText(/2 new posts/).textContent).toContain("and 2 sources you added");
    expect(screen.getByText(/Too much source text/).textContent).toContain("“First long source” was shortened");
    expect(screen.queryByText("Format modeled on")).toBeNull();
    cleanup();
    render(<DraftResults idea="idea" res={makeResponse({ sources_cut: ["X", "Y"], evidence: { posts: [], sources: [] } })} posts={new Map()} />);
    expect(screen.getByText(/Too much source text/).textContent).toContain("were shortened");
    expect(screen.getByText(/2 new posts/).textContent).not.toContain("you added");
    expect(screen.queryByText("Facts from")).toBeNull();
  });

  // Unit test: clicking Copy writes the draft text to the clipboard and the button then says "Copied".
  // Why: copying is how a chosen draft leaves the app, so it must copy the exact text and confirm it.
  it("copies a draft to the clipboard", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    setClipboard(writeText);
    render(<DraftResults idea="idea" res={makeResponse()} posts={new Map()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Copy draft" })[1]);
    expect(writeText).toHaveBeenCalledWith("Draft two text");
    expect(await screen.findByText("Copied")).toBeTruthy();
  });

  // Unit test: when the clipboard refuses, the button keeps saying "Copy" and nothing throws.
  // Why: clipboard access is blocked in insecure contexts; the page must stay usable with selectable text.
  it("stays on Copy when the clipboard is blocked", async () => {
    const writeText = vi.fn().mockRejectedValue(new Error("denied"));
    setClipboard(writeText);
    render(<DraftResults idea="idea" res={makeResponse()} posts={new Map()} />);
    fireEvent.click(screen.getAllByRole("button", { name: "Copy draft" })[0]);
    await vi.waitFor(() => expect(writeText).toHaveBeenCalled());
    await Promise.resolve();
    expect(screen.queryByText("Copied")).toBeNull();
  });
});
