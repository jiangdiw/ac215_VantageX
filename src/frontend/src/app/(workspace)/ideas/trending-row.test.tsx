// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TrendSuggestions } from "@/lib/trends-contract";

import { TrendingRow } from "./trending-row";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** Three suggestions as GET /api/trends returns them. */
function trends(mode: "live" | "demo" = "live"): TrendSuggestions {
  return {
    mode,
    as_of_week: "2026-11-23",
    items: [
      { name: "qwen3.8", display: "Qwen3.8", score: 2.1, sources: ["github"], reason: "fast star growth" },
      { name: "dspy", display: "DSPy", score: 1.4, sources: ["arxiv"], reason: null },
      { name: "mamba", display: "Mamba", score: 0.9, sources: [], reason: null },
    ],
  };
}

/** Stub global fetch so GET /api/trends answers with the given status and body. */
function stubTrends(status: number, body: unknown) {
  const fetchMock = vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

// Isolation tests of TrendingRow with GET /api/trends faked.
describe("TrendingRow", () => {
  // Isolation test: a name found in the user's sources gets a marker, a tooltip saying where, and the row a legend.
  // Why: users should see which trends touch their own work before they pick one.
  it("marks names from the user's sources", async () => {
    const data = trends();
    data.items[0] = { ...data.items[0], match: "Paper (2×)" };
    stubTrends(200, data);
    render(<TrendingRow onPick={vi.fn()} disabled={false} />);
    const chip = await screen.findByRole("button", { name: /Qwen3\.8/ });
    expect(chip.getAttribute("title")).toBe("In your sources: Paper (2×)");
    expect(screen.getByLabelText("In your sources")).toBeTruthy();
    expect(screen.getByText("• in your sources")).toBeTruthy();
    expect(screen.getByRole("button", { name: "DSPy" }).getAttribute("title")).toBeNull();
  });

  // Isolation test: the row loads the 3 suggestions with the week, and clicking one passes it to onPick.
  // Why: trending names are the one-click starting point for a post, so the right suggestion must reach the studio.
  it("shows suggestions and reports a pick", async () => {
    const fetchMock = stubTrends(200, trends());
    const onPick = vi.fn();
    const { container } = render(<TrendingRow onPick={onPick} disabled={false} />);
    expect(container.querySelector("[class*='h-8']")).not.toBeNull();
    const button = await screen.findByRole("button", { name: "Qwen3.8" });
    expect(fetchMock).toHaveBeenCalledWith("/api/trends");
    expect(screen.getAllByRole("button")).toHaveLength(3);
    expect(button.getAttribute("title")).toBe("Ranked high because: fast star growth");
    expect(screen.getByRole("button", { name: "DSPy" }).getAttribute("title")).toBeNull();
    expect(screen.getByText("as of 2026-11-23")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "DSPy" }));
    expect(onPick).toHaveBeenCalledWith(expect.objectContaining({ name: "dspy", display: "DSPy" }));
  });

  // Isolation test: demo data shows a "Demo data" badge, and disabled turns the buttons off.
  // Why: users must know when trends are synthetic, and must not start a post while another request runs.
  it("marks demo data and respects disabled", async () => {
    stubTrends(200, trends("demo"));
    render(<TrendingRow onPick={() => {}} disabled />);
    expect(await screen.findByText("Demo data")).toBeTruthy();
    expect((screen.getByRole("button", { name: "Mamba" }) as HTMLButtonElement).disabled).toBe(true);
  });

  // Isolation test: the row disappears when the trend service fails, returns a malformed body, or has no items.
  // Why: trends are optional; an outage must not leave a broken row on the ideas page.
  it.each([
    ["an error status", 503, { error: "down" }],
    ["a malformed body", 200, { nope: true }],
    ["no items", 200, { mode: "live", as_of_week: "2026-11-23", items: [] }],
  ])("hides itself on %s", async (_label, status, body) => {
    const fetchMock = stubTrends(status, body);
    const { container } = render(<TrendingRow onPick={() => {}} disabled={false} />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    await waitFor(() => expect(container.innerHTML).toBe(""));
  });
});
