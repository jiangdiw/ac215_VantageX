import { describe, expect, it } from "vitest";

import { graphemeCount, linkFacets, postProblem } from "./bluesky-rules";

describe("Bluesky posting rules", () => {
  // Unit test: graphemeCount counts user-perceived characters, so an emoji with a skin tone counts as one.
  // Why: Bluesky limits posts by graphemes; counting UTF-16 units would reject valid posts.
  it("counts graphemes, not code units", () => {
    expect(graphemeCount("👍🏽")).toBe(1);
    expect(graphemeCount("abc")).toBe(3);
  });

  // Unit test: postProblem accepts exactly 300 graphemes and rejects 301 with the count.
  // Why: the publish dialog and the server must enforce the same limit.
  it("enforces the 300 character limit", () => {
    expect(postProblem("a".repeat(300), [])).toBeNull();
    expect(postProblem("a".repeat(301), [])).toBe("Bluesky posts are at most 300 characters (this one has 301).");
  });

  // Unit test: postProblem rejects empty text and text made only of spaces.
  // Why: an empty post is not a post; the user should be told before anything is sent.
  it("rejects empty text", () => {
    expect(postProblem("   ", [])).toBe("Write something to post.");
  });

  // Unit test: postProblem allows up to four images or one video, never both, and checks file types and sizes.
  // Why: these are Bluesky's embed rules; breaking them would fail at Bluesky after the user already confirmed.
  it("checks media count, types, sizes and mixing", () => {
    const image = { type: "image/png", size: 1000 };
    expect(postProblem("hi there", [image, image, image, image])).toBeNull();
    expect(postProblem("hi there", [image, image, image, image, image])).toBe("A post can have up to 4 images.");
    expect(postProblem("hi there", [image, { type: "video/mp4", size: 10 }])).toBe(
      "A post can have images or one video, not both.",
    );
    expect(postProblem("hi there", [{ type: "video/mp4", size: 10 }, { type: "video/mp4", size: 10 }])).toBe(
      "A post can have one video.",
    );
    expect(postProblem("hi there", [{ type: "image/png", size: 1_000_001 }])).toBe(
      "Each image must be 1 MB or smaller. Compress it and try again.",
    );
    expect(postProblem("hi there", [{ type: "video/mp4", size: 30_000_001 }])).toBe("The video must be 30 MB or smaller.");
    expect(postProblem("hi there", [{ type: "application/pdf", size: 10 }])).toBe(
      "Attach JPEG, PNG or WebP images, or one MP4 video.",
    );
  });

  // Unit test: linkFacets marks each URL with UTF-8 byte offsets, also after non-ASCII text, and drops trailing punctuation.
  // Why: Bluesky does not link URLs by itself, and positions are bytes; wrong offsets would link the wrong words.
  it("marks links with UTF-8 byte offsets", () => {
    const text = "数据 https://example.com/a. More";
    const [facet] = linkFacets(text);
    const bytes = new TextEncoder().encode(text);
    expect(new TextDecoder().decode(bytes.slice(facet.index.byteStart, facet.index.byteEnd))).toBe("https://example.com/a");
    expect(facet.features[0]).toEqual({ $type: "app.bsky.richtext.facet#link", uri: "https://example.com/a" });
  });
});
