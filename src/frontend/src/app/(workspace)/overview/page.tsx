import { ArrowRight, BarChart3, BookText, Lightbulb } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { Card, PageHeader } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";

export const metadata: Metadata = { title: "Overview" };

const ACTIONS = [
  {
    href: "/ideas",
    icon: Lightbulb,
    title: "Check an idea",
    body: "Find the most similar posts from researchers in your niche and how they performed.",
    status: "Available",
  },
  {
    href: "/published",
    icon: BarChart3,
    title: "Review a published post",
    body: "See a post's 24-hour snapshot, the evidence behind it and a proposed next experiment.",
    status: "Preview",
  },
  {
    href: "/library",
    icon: BookText,
    title: "Add your material",
    body: "Papers, screenshots, notes and voice memos become the evidence your drafts cite.",
    status: "Coming next",
  },
];

async function Greeting() {
  const user = await getCurrentUser();
  return <>Welcome, {user.profile.displayName || user.name}</>;
}

export default function OverviewPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Overview" subtitle="Your workspace at a glance." />
      <p className="text-lg font-medium">
        <Suspense fallback="Welcome">
          <Greeting />
        </Suspense>
      </p>
      <div className="grid gap-4 md:grid-cols-3">
        {ACTIONS.map(({ href, icon: Icon, title, body, status }) => (
          <Link key={href} href={href} className="group">
            <Card className="flex h-full flex-col p-5 transition-colors group-hover:border-line-strong">
              <div className="flex items-center justify-between">
                <Icon className="size-5 text-muted" strokeWidth={1.75} />
                <span className="text-xs text-subtle">{status}</span>
              </div>
              <h2 className="mt-4 font-medium">{title}</h2>
              <p className="mt-1 flex-1 text-sm text-muted">{body}</p>
              <span className="mt-4 inline-flex items-center gap-1 text-sm text-muted group-hover:text-fg">
                Open <ArrowRight className="size-3.5" />
              </span>
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
