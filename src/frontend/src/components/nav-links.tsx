"use client";

import { BarChart3, BookText, LayoutDashboard, PenLine } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cx } from "./ui";

export const NAV = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/ideas", label: "Ideas and drafts", icon: PenLine },
  { href: "/library", label: "Source library", icon: BookText },
  { href: "/published", label: "Published", icon: BarChart3, soon: true },
] as const;

export function NavLinks({ compact = false }: { compact?: boolean }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Workspace" className={cx(compact ? "flex gap-1" : "flex flex-col gap-0.5")}>
      {NAV.map((item) => {
        const { href, label, icon: Icon } = item;
        const soon = "soon" in item && item.soon;
        const base = cx(
          "flex items-center gap-3 rounded-control text-sm transition-colors",
          compact ? "p-2" : "px-3 py-2",
        );
        if (soon) {
          if (compact) return null;
          return (
            <span
              key={href}
              aria-disabled="true"
              title="Publishing and 24-hour reviews are coming soon"
              className={cx(base, "cursor-not-allowed text-subtle/70")}
            >
              <Icon className="size-[18px] shrink-0" strokeWidth={1.75} />
              {label}
              <span className="ml-auto rounded-full border border-line px-1.5 py-px text-[10px] font-medium tracking-wide text-subtle uppercase">
                Soon
              </span>
            </span>
          );
        }
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            title={label}
            className={cx(
              base,
              active ? "bg-white/[0.06] text-fg" : "text-muted hover:bg-white/[0.04] hover:text-fg",
            )}
          >
            <Icon className={cx("size-[18px] shrink-0", active && "text-accent")} strokeWidth={1.75} />
            {!compact && label}
          </Link>
        );
      })}
    </nav>
  );
}
