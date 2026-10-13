import Link from "next/link";
import { Suspense, type ReactNode } from "react";

import { getCurrentUser } from "@/lib/dal";

import { NavLinks } from "./nav-links";
import { AgentMark } from "./ui";

async function UserMenu() {
  const user = await getCurrentUser();
  const initial = (user.profile.displayName || user.name).charAt(0).toUpperCase();
  return (
    <Link
      href="/account"
      className="flex items-center gap-3 rounded-control px-2 py-2 transition-colors hover:bg-surface-2"
    >
      <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-surface-3 text-sm font-medium">
        {initial}
      </span>
      <span className="min-w-0">
        <span className="block truncate text-sm font-medium">{user.profile.displayName || user.name}</span>
        <span className="block truncate text-xs text-subtle">
          {user.workspace === "demo" ? "Demo workspace" : "Personal workspace"}
        </span>
      </span>
    </Link>
  );
}

function UserMenuSkeleton() {
  return (
    <div className="flex items-center gap-3 px-2 py-2">
      <span className="size-8 rounded-full bg-surface-3" />
      <span className="h-3 w-24 rounded bg-surface-3" />
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-line bg-bg px-3 py-5 md:flex">
        <Link href="/overview" className="mb-8 flex items-center gap-2.5 px-2">
          <AgentMark size={24} />
          <span className="text-lg font-semibold">VantageX</span>
        </Link>
        <NavLinks />
        <div className="mt-auto border-t border-line pt-3">
          <Suspense fallback={<UserMenuSkeleton />}>
            <UserMenu />
          </Suspense>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-center gap-2.5 border-b border-line px-4 py-3 md:hidden">
          <AgentMark size={20} />
          <span className="font-semibold">VantageX</span>
          <div className="ml-auto">
            <NavLinks compact />
          </div>
        </div>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-6 md:px-8 md:py-8">{children}</main>
      </div>
    </div>
  );
}
