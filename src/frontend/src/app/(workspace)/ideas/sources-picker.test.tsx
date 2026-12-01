// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Material } from "@/lib/materials-contract";

import { SourcesPicker } from "./sources-picker";

vi.mock("next/link", () => ({
  default: ({ href, children, ...rest }: { href: string; children: ReactNode }) => (
    <a href={href} {...rest}>
      {children}
    </a>
  ),
}));

afterEach(cleanup);

/** A library entry with the given id, title and permission. */
function material(id: string, title: string, permission: Material["permission"] = "publishable"): Material {
  return { material_id: id, title, permission, source: "x.pdf", chars: 100, kind: "pdf", pages: 1, url: null, truncated: false, added_at: null };
}

const LIB = [material("m1", "Judges paper"), material("m2", "Eval notes"), material("m3", "Lab secrets", "internal")];

// Unit tests of SourcesPicker (rendered alone with in-memory materials and a spy onChange).
describe("SourcesPicker", () => {
  // Unit test: while materials load, the button reads "Sources" and is disabled.
  // Why: picking before the list arrives would send ids the user never saw.
  it("is disabled while loading", () => {
    render(<SourcesPicker materials={null} selected={[]} onChange={() => {}} />);
    const btn = screen.getByRole("button", { name: /Sources/ });
    expect((btn as HTMLButtonElement).disabled).toBe(true);
  });

  // Unit test: with no publishable sources the picker becomes an "Add sources to cite" link to the library.
  // Why: drafts can only cite publishable sources, so the next useful step is adding one.
  it("links to the library when nothing is publishable", () => {
    render(<SourcesPicker materials={[material("m3", "Secret", "internal")]} selected={[]} onChange={() => {}} />);
    expect(screen.getByRole("link", { name: /Add sources to cite/ }).getAttribute("href")).toBe("/library");
  });

  // Unit test: with nothing selected the label says "All sources" and the menu lists publishable sources as buttons and internal ones as locked rows.
  // Why: an empty selection means "all" in the API, and internal sources must be visibly unselectable.
  it("lists publishable and internal sources", () => {
    render(<SourcesPicker materials={LIB} selected={[]} onChange={() => {}} />);
    const trigger = screen.getByRole("button", { name: /All sources · 2/ });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByRole("button", { name: /All publishable sources/ })).toBeTruthy();
    expect(screen.getByRole("button", { name: /Judges paper/ })).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Lab secrets/ })).toBeNull();
    expect(screen.getByText("Lab secrets").parentElement?.getAttribute("title")).toBe("Internal sources never reach the drafting model");
    expect(screen.getByText("internal")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Manage sources" }).getAttribute("href")).toBe("/library");
  });

  // Unit test: clicking a source adds or removes its id, and "All publishable sources" clears the selection.
  // Why: the selection becomes the draft request's material_ids, so toggling must produce exactly the right list.
  it("toggles sources", () => {
    const onChange = vi.fn();
    render(<SourcesPicker materials={LIB} selected={["m1"]} onChange={onChange} />);
    fireEvent.click(screen.getByRole("button", { name: /1 of 2 sources/ }));
    fireEvent.click(screen.getByRole("button", { name: /Eval notes/ }));
    expect(onChange).toHaveBeenLastCalledWith(["m1", "m2"]);
    fireEvent.click(screen.getByRole("button", { name: /Judges paper/ }));
    expect(onChange).toHaveBeenLastCalledWith([]);
    fireEvent.click(screen.getByRole("button", { name: /All publishable sources/ }));
    expect(onChange).toHaveBeenLastCalledWith([]);
  });

  // Unit test: the menu closes on Escape and on a click outside, but not on a click inside.
  // Why: an open popover that cannot be dismissed covers the composer buttons.
  it("closes on Escape and outside click", () => {
    render(
      <div>
        <p>outside</p>
        <SourcesPicker materials={LIB} selected={[]} onChange={() => {}} />
      </div>,
    );
    const trigger = screen.getByRole("button", { name: /All sources/ });
    fireEvent.click(trigger);
    fireEvent.mouseDown(screen.getByText("Judges paper"));
    expect(screen.queryByText("Drafts cite passages from these sources.")).not.toBeNull();
    fireEvent.keyDown(document, { key: "a" });
    expect(screen.queryByText("Drafts cite passages from these sources.")).not.toBeNull();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByText("Drafts cite passages from these sources.")).toBeNull();
    fireEvent.click(trigger);
    fireEvent.mouseDown(screen.getByText("outside"));
    expect(screen.queryByText("Drafts cite passages from these sources.")).toBeNull();
  });
});
