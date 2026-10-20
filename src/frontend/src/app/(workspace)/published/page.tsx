import { BarChart3, Clock, MessageSquareText, Repeat } from "lucide-react";
import type { Metadata } from "next";

import { Badge, ButtonLink, Card, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Published" };

const PLANNED = [
  { icon: BarChart3, title: "24-hour snapshot", body: "Likes, reposts, replies and quotes a day after posting, against your usual." },
  { icon: MessageSquareText, title: "Review with the agent", body: "What worked, with the evidence behind it: the post, similar peer posts, your sources." },
  { icon: Repeat, title: "Next experiment", body: "One concrete follow-up to test, turned into a new draft in one click." },
];

/** Not in the navigation yet (it shows as "Soon"); reachable only by URL. */
export default function PublishedPage() {
  return (
    <div className="space-y-8">
      <PageHeader
        title="Published"
        badge={<Badge tone="accent">Coming soon</Badge>}
        subtitle="Track how the posts you publish land, and decide what to try next."
      />
      <Card className="p-6">
        <div className="flex items-center gap-2 text-sm text-muted">
          <Clock className="size-4" /> Planned after the ranker (MS3)
        </div>
        <div className="mt-5 grid gap-4 md:grid-cols-3">
          {PLANNED.map(({ icon: Icon, title, body }) => (
            <div key={title} className="rounded-xl border border-line bg-surface-2/50 p-4">
              <Icon className="size-5 text-subtle" strokeWidth={1.75} />
              <p className="mt-3 font-medium">{title}</p>
              <p className="mt-1 text-sm text-muted">{body}</p>
            </div>
          ))}
        </div>
        <div className="mt-6">
          <ButtonLink href="/ideas" variant="secondary">
            Draft a post meanwhile
          </ButtonLink>
        </div>
      </Card>
    </div>
  );
}
