"use client";

import { BarChart3, BookText, FlaskConical, House, Lightbulb } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cx } from "./ui";

export const NAV = [
  { href: "/overview", label: "Overview", icon: House },
  { href: "/library", label: "Source library", icon: BookText },
  { href: "/ideas", label: "Ideas and drafts", icon: Lightbulb },
  { href: "/published", label: "Published", icon: BarChart3 },
  { href: "/experiments", label: "Experiments", icon: FlaskConical },
] as const;

export function NavLinks({ compact = false }: { compact?: boolean }) {
  const pathname = usePathname();
  return (
    <nav aria-label="Workspace" className={cx(compact ? "flex gap-1" : "flex flex-col gap-1")}>
      {NAV.map(({ href, label, icon: Icon }) => {
        const active = pathname === href || pathname.startsWith(`${href}/`);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            title={label}
            className={cx(
              "flex items-center gap-3 rounded-control text-sm transition-colors",
              compact ? "p-2" : "px-3 py-2.5",
              active ? "bg-surface-2 text-fg" : "text-muted hover:bg-surface-2/60 hover:text-fg",
            )}
          >
            <Icon className="size-[18px] shrink-0" strokeWidth={1.75} />
            {!compact && label}
          </Link>
        );
      })}
    </nav>
  );
}
