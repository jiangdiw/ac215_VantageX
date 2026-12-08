"use client";

import { BarChart3, BookText, LayoutDashboard, PenLine, TrendingUp } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

import { cx } from "./ui";

export const NAV = [
  { href: "/overview", label: "Overview", icon: LayoutDashboard },
  { href: "/trends", label: "Trend radar", icon: TrendingUp },
  { href: "/ideas", label: "Ideas and drafts", icon: PenLine },
  { href: "/library", label: "Source library", icon: BookText },
  { href: "/published", label: "Published", icon: BarChart3, soon: true },
] as const;

/**
 * Workspace navigation. The current path is runtime data on dynamic routes (e.g. /trends/[name]), so reading it sits
 * inside Suspense; the fallback is the same list with nothing highlighted.
 */
export function NavLinks({ compact = false }: { compact?: boolean }) {
  return (
    <Suspense fallback={<NavList compact={compact} pathname={null} />}>
      <CurrentNav compact={compact} />
    </Suspense>
  );
}

/** The navigation with the current section highlighted. */
function CurrentNav({ compact }: { compact: boolean }) {
  return <NavList compact={compact} pathname={usePathname()} />;
}

/** The navigation links; `pathname` (or null when not known yet) decides which one is highlighted. */
function NavList({ compact, pathname }: { compact: boolean; pathname: string | null }) {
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
        const active = pathname !== null && (pathname === href || pathname.startsWith(`${href}/`));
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
