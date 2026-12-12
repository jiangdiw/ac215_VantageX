// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { PublishDialog } from "./publish-dialog";

vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

const CONNECTED = { connected: true, handle: "ada.bsky.social" };

/** Answers GET /api/bluesky with `status` and POST /api/bluesky/publish with `publish`; records calls. */
function mockApi(status: unknown, publish: () => Response = () => new Response(JSON.stringify({})) ) {
  const fn = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async (url) => {
    if (url === "/api/bluesky") return new Response(JSON.stringify(status), { status: 200 });
    if (url === "/api/bluesky/publish") return publish();
    throw new Error(`unexpected ${url}`);
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

beforeEach(() => {
  vi.unstubAllGlobals();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("PublishDialog", () => {
  // Isolation test: the dialog shows the draft text for editing with a counter, and publishes it with the confirm flag.
  // Why: the user previews and confirms the exact text that goes public; the server requires confirm=yes.
  it("shows the draft, counts characters and publishes with confirmation", async () => {
    const fn = mockApi(CONNECTED, () => new Response(JSON.stringify({ url: "https://bsky.app/profile/ada.bsky.social/post/3kx", handle: "ada.bsky.social" }), { status: 200 }));
    render(<PublishDialog text="Hello from the draft" onClose={() => undefined} />);
    expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("Hello from the draft");
    expect(screen.getByText("20 / 300 characters")).toBeTruthy();
    await screen.findByText("This goes out publicly from @ada.bsky.social.");

    fireEvent.click(screen.getByRole("button", { name: "Publish to Bluesky" }));
    await screen.findByText("Posted to Bluesky");
    expect(screen.getByRole("link", { name: "View post" }).getAttribute("href")).toBe(
      "https://bsky.app/profile/ada.bsky.social/post/3kx",
    );
    const publishCall = fn.mock.calls.find(([url]) => url === "/api/bluesky/publish")!;
    const form = (publishCall[1] as RequestInit).body as FormData;
    expect(form.get("confirm")).toBe("yes");
    expect(form.get("text")).toBe("Hello from the draft");
  });

  // Isolation test: without a connected account the dialog explains how to connect and cannot publish.
  // Why: a publish attempt without credentials would only fail; the user should be sent to the Account page.
  it("asks the user to connect first", async () => {
    mockApi({ connected: false, handle: null });
    render(<PublishDialog text="Hello from the draft" onClose={() => undefined} />);
    expect(await screen.findByRole("link", { name: "Connect Bluesky on the Account page" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Publish to Bluesky" }).hasAttribute("disabled")).toBe(true);
  });

  // Isolation test: text over 300 characters shows the limit message and disables publishing.
  // Why: the same limit the server enforces is shown before the user can press the button.
  it("blocks publishing over the character limit", async () => {
    mockApi(CONNECTED);
    render(<PublishDialog text="Hello" onClose={() => undefined} />);
    await screen.findByText("This goes out publicly from @ada.bsky.social.");
    fireEvent.change(screen.getByRole("textbox"), { target: { value: "a".repeat(301) } });
    expect(screen.getByText("Bluesky posts are at most 300 characters (this one has 301).")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Publish to Bluesky" }).hasAttribute("disabled")).toBe(true);
  });

  // Isolation test: an attachment of a type Bluesky does not take is refused in the dialog.
  // Why: the user should learn this before publishing, not from a failed request.
  it("refuses attachments Bluesky cannot take", async () => {
    mockApi(CONNECTED);
    const { container } = render(<PublishDialog text="Hello there" onClose={() => undefined} />);
    await screen.findByText("This goes out publicly from @ada.bsky.social.");
    const input = container.querySelector('input[type="file"]') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [new File(["x"], "notes.pdf", { type: "application/pdf" })] } });
    expect(screen.getByText("Attach JPEG, PNG or WebP images, or one MP4 video.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Publish to Bluesky" }).hasAttribute("disabled")).toBe(true);
  });

  // Isolation test: a failed publish shows the server's plain message and keeps the text for another try.
  // Why: nothing the user wrote should be lost when Bluesky is down or refuses the login.
  it("keeps the text and shows the error when publishing fails", async () => {
    mockApi(CONNECTED, () => new Response(JSON.stringify({ error: "Could not reach Bluesky. Please try again in a moment." }), { status: 502 }));
    render(<PublishDialog text="Hello there" onClose={() => undefined} />);
    await screen.findByText("This goes out publicly from @ada.bsky.social.");
    fireEvent.click(screen.getByRole("button", { name: "Publish to Bluesky" }));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByText("Could not reach Bluesky. Please try again in a moment.")).toBeTruthy();
    await waitFor(() => expect((screen.getByRole("textbox") as HTMLTextAreaElement).value).toBe("Hello there"));
  });
});
