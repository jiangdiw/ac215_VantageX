// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RetrievedPost } from "@/lib/retrieval-contract";

import { PostCard, formatRelative } from "./post-card";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

afterEach(cleanup);

/** A realistic peer post as /api/retrieve returns it; fields can be overridden per test. */
function makePost(over: Partial<RetrievedPost> = {}): RetrievedPost {
  return {
    post_id: "p1",
    author: "alice.bsky.social",
    author_followers: 12345,
    created_at: "2026-11-20T10:00:00Z",
    text: "We found LLM judges disagree with humans.",
    similarity: 0.873,
    y: Math.log(2.5),
    likes: 1,
    reposts: 2,
    replies: 1,
    quotes: 0,
    url: "https://bsky.app/profile/alice/post/1",
    media: [],
    quoted: null,
    ...over,
  };
}

// Unit tests of formatRelative (the engagement multiplier label shared by post cards and draft chips).
describe("formatRelative", () => {
  // Unit test: a log ratio is shown as a multiplier with one decimal below 10 and none above, and null as "No baseline yet".
  // Why: the multiplier is the main engagement signal users read, so its rounding and the missing case must be stable.
  it("formats log ratios as multipliers", () => {
    expect(formatRelative(null)).toBe("No baseline yet");
    expect(formatRelative(Math.log(2.5))).toBe("2.5× author's usual");
    expect(formatRelative(Math.log(42))).toBe("42× author's usual");
  });
});

// Unit tests of PostCard (one peer or live post rendered alone from in-memory props).
describe("PostCard", () => {
  // Unit test: a peer post shows rank, author, followers, date, match %, engagement multiplier, counts and the Bluesky link.
  // Why: these are the facts users compare similar posts by; a missing field hides why a post is relevant.
  it("shows author, engagement and link for a peer post", () => {
    const { container } = render(<PostCard post={makePost()} rank={2} />);
    expect(container.querySelector("#post-p1")).not.toBeNull();
    expect(screen.getByText("2")).toBeTruthy();
    expect(screen.getByText("@alice.bsky.social")).toBeTruthy();
    expect(screen.getByText(`${(12345).toLocaleString()} followers`)).toBeTruthy();
    expect(screen.getByText("· 2026-11-20")).toBeTruthy();
    expect(screen.getByText("87% match")).toBeTruthy();
    expect(screen.getByText("2.5× author's usual").className).toContain("text-success");
    expect(screen.getByText("1 like")).toBeTruthy();
    expect(screen.getByText("2 reposts")).toBeTruthy();
    expect(screen.getByText("1 reply")).toBeTruthy();
    expect(screen.getByText("0 quotes")).toBeTruthy();
    const link = screen.getByRole("link", { name: /View on Bluesky/ });
    expect(link.getAttribute("href")).toBe("https://bsky.app/profile/alice/post/1");
    expect(link.getAttribute("target")).toBe("_blank");
  });

  // Unit test: a post without a baseline, followers or URL shows "No baseline yet" and no link; a below-usual post is muted.
  // Why: new authors and older backend rows lack these fields, and the card must not invent them.
  it("handles missing baseline, followers and url", () => {
    render(<PostCard post={makePost({ y: null, author_followers: null, url: null, replies: 3 })} rank={1} />);
    expect(screen.getByText("No baseline yet").className).toContain("text-subtle");
    expect(screen.queryByText(/followers/)).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("3 replies")).toBeTruthy();
    cleanup();
    render(<PostCard post={makePost({ y: Math.log(0.5) })} rank={1} />);
    expect(screen.getByText("0.5× author's usual").className).toContain("text-muted");
  });

  // Unit test: the live variant hides the similarity score and the engagement multiplier.
  // Why: Bluesky search hits are keyword matches with no score or baseline, so showing one would be false.
  it("hides scores for live Bluesky posts", () => {
    render(<PostCard post={makePost()} rank={1} variant="live" />);
    expect(screen.queryByText(/% match/)).toBeNull();
    expect(screen.queryByText(/author's usual/)).toBeNull();
    expect(screen.getByText("1 like")).toBeTruthy();
  });

  // Unit test: photos, videos with a duration, GIFs and plain videos render as linked tiles with the right labels.
  // Why: media are hotlinked previews whose playback happens on the original site, so each tile must link there.
  it("renders a media grid of linked tiles", () => {
    render(
      <PostCard
        post={makePost({
          media: [
            { type: "photo", url: "https://img/1.jpg", width: 800, height: 600, duration_ms: null },
            { type: "video", url: "https://img/2.jpg", width: null, height: null, duration_ms: 75_000 },
            { type: "gif", url: "https://img/3.jpg", width: null, height: null, duration_ms: null },
            { type: "video", url: "https://img/4.jpg", width: null, height: null, duration_ms: null },
            { type: "photo", url: "https://img/5.jpg", width: null, height: null, duration_ms: null },
          ],
        })}
        rank={1}
      />,
    );
    expect(screen.getAllByRole("img")).toHaveLength(4);
    expect(screen.getByRole("link", { name: "Open the post on X" })).toBeTruthy();
    expect(screen.getAllByRole("link", { name: "Play on X" })).toHaveLength(3);
    expect(screen.getByText("1:15")).toBeTruthy();
    expect(screen.getByText("GIF")).toBeTruthy();
    expect(screen.getByText("Video")).toBeTruthy();
  });

  // Unit test: a single photo on a post with no URL keeps its own aspect ratio and is not a link.
  // Why: without a URL there is nowhere to send the click, and one image should not be cropped to 16:9.
  it("renders a single unlinked photo with its own aspect ratio", () => {
    render(
      <PostCard
        post={makePost({ url: null, media: [{ type: "photo", url: "https://img/1.jpg", width: 4, height: 3, duration_ms: null }] })}
        rank={1}
      />,
    );
    const img = screen.getByRole("img", { name: "Photo attached to the post" });
    expect(img.style.aspectRatio).toBe("4 / 3");
    expect(img.closest("a")).toBeNull();
  });

  // Unit test: a quoted post shows its author, handle, date, text, link and media inside the card.
  // Why: the quoted post is often the substance of a share, so users need to see what was quoted.
  it("shows a quoted post", () => {
    render(
      <PostCard
        post={makePost({
          url: null,
          quoted: {
            post_id: "q1",
            author: "bob",
            author_name: "Bob Smith",
            created_at: "2026-11-01T00:00:00Z",
            text: "Original finding.",
            url: "https://bsky.app/profile/bob/post/q1",
            media: [{ type: "photo", url: "https://img/q.jpg", width: null, height: null, duration_ms: null }],
          },
        })}
        rank={1}
      />,
    );
    expect(screen.getByText("Quoting")).toBeTruthy();
    expect(screen.getByText("Bob Smith")).toBeTruthy();
    expect(screen.getByText("@bob")).toBeTruthy();
    expect(screen.getByText("· 2026-11-01")).toBeTruthy();
    expect(screen.getByText("Original finding.")).toBeTruthy();
    expect(screen.getByRole("link", { name: /View on Bluesky/ }).getAttribute("href")).toBe("https://bsky.app/profile/bob/post/q1");
    expect(screen.getByRole("img")).toBeTruthy();
  });

  // Unit test: a quoted post with only text shows no author, date or link.
  // Why: quoted posts from deleted or private accounts carry only text, and the card must not crash on the gaps.
  it("shows a bare quoted post", () => {
    render(
      <PostCard
        post={makePost({
          url: null,
          quoted: { post_id: "q2", author: null, author_name: null, created_at: null, text: "Bare.", url: null, media: [] },
        })}
        rank={1}
      />,
    );
    expect(screen.getByText("Bare.")).toBeTruthy();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
