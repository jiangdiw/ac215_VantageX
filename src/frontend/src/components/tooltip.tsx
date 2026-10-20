"use client";

import { useId, useState, type ReactNode } from "react";

import { cx } from "./ui";

/**
 * Short explanation on hover or keyboard focus. The trigger is focusable and linked to the
 * bubble with aria-describedby (read even while hidden); Escape closes it. Dotted underline
 * marks explained terms.
 */
export function Tooltip({
  content,
  children,
  align = "start",
  className,
}: {
  content: ReactNode;
  children: ReactNode;
  align?: "start" | "end";
  className?: string;
}) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-flex" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <span
        tabIndex={0}
        aria-describedby={id}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        className={cx("cursor-help underline decoration-subtle decoration-dotted underline-offset-4", className)}
      >
        {children}
      </span>
      <span
        role="tooltip"
        id={id}
        className={cx(
          "absolute bottom-full z-30 mb-2 w-72 max-w-[calc(100vw-2rem)] rounded-lg border border-line-strong bg-surface-3 px-3 py-2.5",
          "text-left text-xs font-normal leading-relaxed text-fg transition-opacity",
          align === "end" ? "right-0" : "left-0",
          open ? "opacity-100" : "hidden",
        )}
      >
        {content}
      </span>
    </span>
  );
}
