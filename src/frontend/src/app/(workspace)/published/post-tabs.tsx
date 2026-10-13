"use client";

import { useState } from "react";

import { cx } from "@/components/ui";

const TABS = ["All posts", "With images", "Experiments"] as const;

export function PostTabs() {
  const [active, setActive] = useState<(typeof TABS)[number]>("All posts");
  return (
    <div role="tablist" aria-label="Filter posts" className="flex gap-1">
      {TABS.map((tab) => (
        <button
          key={tab}
          role="tab"
          aria-selected={active === tab}
          onClick={() => setActive(tab)}
          className={cx(
            "rounded-full px-3.5 py-1.5 text-sm transition-colors",
            active === tab ? "bg-surface-3 text-fg" : "text-muted hover:text-fg",
          )}
        >
          {tab}
        </button>
      ))}
    </div>
  );
}
