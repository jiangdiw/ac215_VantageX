import type { Metadata } from "next";
import { Suspense } from "react";

import { PageHeader, Skeleton } from "@/components/ui";

import { Studio } from "./studio";

export const metadata: Metadata = { title: "Ideas and drafts" };

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? null;

/** Deep links: ?source=<material id> (from the library), ?run=<draft run id> (history), ?idea=<text>. */
async function StudioFromLink({ searchParams }: { searchParams: SearchParams }) {
  const sp = await searchParams;
  return <Studio initial={{ source: one(sp.source), run: one(sp.run), idea: one(sp.idea) }} />;
}

export default function IdeasPage({ searchParams }: { searchParams: SearchParams }) {
  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Step 2 · Idea to post"
        title="Ideas and drafts"
        subtitle="Check an idea against what resonated with researchers in your niche, then draft posts grounded in your own sources."
      />
      <Suspense fallback={<Skeleton className="h-64 rounded-[20px]" />}>
        <StudioFromLink searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
