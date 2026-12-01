// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  AgentMark,
  Badge,
  Button,
  ButtonLink,
  Card,
  Chip,
  EmptyState,
  Input,
  Label,
  Metric,
  PageHeader,
  SectionHeading,
  Segmented,
  Select,
  Skeleton,
  Spinner,
  StatTile,
  Textarea,
  buttonClass,
  cx,
} from "./ui";

vi.mock("next/link", async () => {
  const React = await import("react");
  return {
    default: ({ href, children, ...rest }: { href: string; children?: ReactNode }) =>
      React.createElement("a", { href, ...rest }, children),
  };
});

afterEach(cleanup);

// Unit tests of the shared UI primitives in ui.tsx (each rendered alone with in-memory props).
describe("ui primitives", () => {
  // Unit test: cx joins the truthy class names and drops false, null and undefined.
  // Why: every component builds conditional class lists with cx; a stray "false" class would leak into the DOM.
  it("cx keeps only truthy class names", () => {
    expect(cx("a", false, null, undefined, "b", "")).toBe("a b");
  });

  // Unit test: buttonClass defaults to the secondary medium button and applies the chosen variant, size and extra class.
  // Why: links styled as buttons (ButtonLink) and buttons must look the same, so both rely on this function.
  it("buttonClass maps variant and size to classes", () => {
    expect(buttonClass()).toContain("bg-surface-2");
    expect(buttonClass()).toContain("h-10");
    const cls = buttonClass("danger", "sm", "w-full");
    expect(cls).toContain("text-danger");
    expect(cls).toContain("h-8");
    expect(cls).toContain("w-full");
  });

  // Unit test: Button passes clicks and native props through, and a disabled Button ignores clicks.
  // Why: forms across the app rely on disabled buttons while a request is in flight.
  it("Button forwards props and respects disabled", () => {
    const onClick = vi.fn();
    render(
      <>
        <Button variant="primary" size="lg" onClick={onClick}>Go</Button>
        <Button disabled onClick={onClick}>Off</Button>
      </>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    fireEvent.click(screen.getByRole("button", { name: "Off" }));
    expect(onClick).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("button", { name: "Go" }).className).toContain("bg-primary");
  });

  // Unit test: ButtonLink renders a link to its href with button styling.
  // Why: navigation actions such as "New draft" are links that must look like buttons.
  it("ButtonLink renders a styled link", () => {
    render(<ButtonLink href="/ideas" variant="ai">New draft</ButtonLink>);
    const link = screen.getByRole("link", { name: "New draft" });
    expect(link.getAttribute("href")).toBe("/ideas");
    expect(link.className).toContain("vx-ai");
  });

  // Unit test: Card, Badge (default and toned), Chip, Label and the three form fields render their content and classes.
  // Why: these primitives carry the design tokens from docs/ui_spec.md; tone classes signal state (e.g. success).
  it("renders containers, badges and form fields", () => {
    render(
      <Card data-testid="card" className="p-4">
        <Badge>Plain</Badge>
        <Badge tone="success">Good</Badge>
        <Chip icon={<i data-testid="chip-icon" />}>Tag</Chip>
        <Label htmlFor="f">Field</Label>
        <Input id="f" defaultValue="hello" />
        <Textarea aria-label="Body" defaultValue="long text" />
        <Select aria-label="Pick" defaultValue="b">
          <option value="a">A</option>
          <option value="b">B</option>
        </Select>
      </Card>,
    );
    expect(screen.getByTestId("card").tagName).toBe("SECTION");
    expect(screen.getByTestId("card").className).toContain("p-4");
    expect(screen.getByText("Plain").className).toContain("bg-surface-2");
    expect(screen.getByText("Good").className).toContain("text-success");
    expect(screen.getByTestId("chip-icon")).toBeTruthy();
    expect((screen.getByLabelText("Field") as HTMLInputElement).value).toBe("hello");
    expect((screen.getByLabelText("Body") as HTMLTextAreaElement).value).toBe("long text");
    expect((screen.getByLabelText("Pick") as HTMLSelectElement).value).toBe("b");
  });

  // Unit test: PageHeader shows title, eyebrow, badge, subtitle and action when given, and only the title otherwise.
  // Why: every page uses this header; optional parts must not leave empty elements behind.
  it("PageHeader renders optional parts only when given", () => {
    const { unmount } = render(
      <PageHeader title="Library" eyebrow="Step 1" subtitle="Your papers" badge={<span>New</span>} action={<button>Act</button>} />,
    );
    expect(screen.getByRole("heading", { level: 1, name: "Library" })).toBeTruthy();
    expect(screen.getByText("Step 1")).toBeTruthy();
    expect(screen.getByText("Your papers")).toBeTruthy();
    expect(screen.getByText("New")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Act" })).toBeTruthy();
    unmount();
    const { container } = render(<PageHeader title="Only" />);
    expect(container.querySelectorAll("p").length).toBe(0);
  });

  // Unit test: SectionHeading, Metric and StatTile show their labels, values, descriptions, hints and icons.
  // Why: dashboard numbers are read from these tiles; a missing hint or value would mislead users.
  it("renders headings, metrics and stat tiles", () => {
    render(
      <>
        <SectionHeading title="Recent" description="Saved runs" action={<a href="/x">Open</a>} className="mt-2" />
        <SectionHeading title="Bare" />
        <Metric label="Posts" value={42} />
        <StatTile label="Sources" value={3} hint="2 publishable" icon={<i data-testid="tile-icon" />} />
        <StatTile label="Plain tile" value={0} />
      </>,
    );
    expect(screen.getByRole("heading", { name: "Recent" })).toBeTruthy();
    expect(screen.getByText("Saved runs")).toBeTruthy();
    expect(screen.getByText("42")).toBeTruthy();
    expect(screen.getByText("2 publishable")).toBeTruthy();
    expect(screen.getByTestId("tile-icon")).toBeTruthy();
    expect(screen.getByText("Plain tile")).toBeTruthy();
  });

  // Unit test: Segmented exposes a labelled radiogroup, marks the current option checked and reports clicks.
  // Why: permission and source-type switches use it; screen readers need the radio semantics.
  it("Segmented works as a radio group", () => {
    const onChange = vi.fn();
    render(
      <Segmented
        label="Mode"
        value="a"
        onChange={onChange}
        options={[
          { value: "a", label: "Alpha" },
          { value: "b", label: "Beta" },
        ]}
      />,
    );
    expect(screen.getByRole("radiogroup", { name: "Mode" })).toBeTruthy();
    expect(screen.getByRole("radio", { name: "Alpha" }).getAttribute("aria-checked")).toBe("true");
    expect(screen.getByRole("radio", { name: "Beta" }).getAttribute("aria-checked")).toBe("false");
    fireEvent.click(screen.getByRole("radio", { name: "Beta" }));
    expect(onChange).toHaveBeenCalledWith("b");
  });

  // Unit test: EmptyState shows icon, title, body and its optional action.
  // Why: empty lists must explain what to do next (ui_spec "states").
  it("EmptyState shows its action only when given", () => {
    const { unmount } = render(
      <EmptyState icon={<i data-testid="es-icon" />} title="Nothing" body="Add one" action={<button>Add</button>} />,
    );
    expect(screen.getByRole("heading", { name: "Nothing" })).toBeTruthy();
    expect(screen.getByText("Add one")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Add" })).toBeTruthy();
    unmount();
    render(<EmptyState icon={<i />} title="Nothing" body="Add one" />);
    expect(screen.queryByRole("button")).toBeNull();
  });

  // Unit test: AgentMark sizes itself from its prop (default 24 px), and Spinner and Skeleton are hidden from screen readers.
  // Why: decorative marks must not be announced, and the mark is used at several sizes.
  it("decorative marks are sized and aria-hidden", () => {
    const { container } = render(
      <>
        <AgentMark />
        <AgentMark size={40} />
        <Spinner />
        <Skeleton className="h-4" />
      </>,
    );
    const spans = container.querySelectorAll<HTMLElement>(":scope > span");
    expect(spans[0].style.width).toBe("24px");
    expect(spans[1].style.width).toBe("40px");
    for (const s of spans) expect(s.getAttribute("aria-hidden")).toBe("true");
    expect(spans[3].className).toContain("h-4");
  });
});
