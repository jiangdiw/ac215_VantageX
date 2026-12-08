// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Tooltip } from "./tooltip";

afterEach(cleanup);

/** True when the tooltip bubble is shown (the component toggles between "opacity-100" and "hidden"). */
function isOpen(bubble: HTMLElement): boolean {
  return bubble.classList.contains("opacity-100") && !bubble.classList.contains("hidden");
}

// Unit tests of the Tooltip component (rendered in jsdom).
describe("Tooltip", () => {
  // Unit test: the bubble is hidden at first, linked to its trigger with aria-describedby, and opens on keyboard
  // focus and on hover.
  // Why: explained terms must be readable with a mouse and with a keyboard or screen reader (ui_spec accessibility).
  it("opens on focus and hover and is linked to its trigger", () => {
    render(<Tooltip content="Ranks names; not a probability">score</Tooltip>);
    const trigger = screen.getByText("score");
    const bubble = screen.getByRole("tooltip", { hidden: true });
    expect(trigger.getAttribute("aria-describedby")).toBe(bubble.id);
    expect(isOpen(bubble)).toBe(false);

    fireEvent.focus(trigger);
    expect(isOpen(bubble)).toBe(true);
    fireEvent.blur(trigger);
    expect(isOpen(bubble)).toBe(false);
    fireEvent.mouseEnter(trigger.parentElement!);
    expect(isOpen(bubble)).toBe(true);
    fireEvent.mouseLeave(trigger.parentElement!);
    expect(isOpen(bubble)).toBe(false);
  });

  // Unit test: pressing Escape on the focused trigger closes an open tooltip.
  // Why: a bubble that cannot be dismissed from the keyboard can cover content (WCAG "dismissible" rule).
  it("closes on Escape", () => {
    render(<Tooltip content="Explanation">term</Tooltip>);
    const trigger = screen.getByText("term");
    fireEvent.focus(trigger);
    fireEvent.keyDown(trigger, { key: "Escape" });
    expect(isOpen(screen.getByRole("tooltip", { hidden: true }))).toBe(false);
  });
});
