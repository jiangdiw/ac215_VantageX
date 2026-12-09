import type { Metadata } from "next";
import { Suspense } from "react";

import { Card, PageHeader } from "@/components/ui";
import { postUrl } from "@/lib/bluesky-api";
import { listPublishedPosts } from "@/lib/bluesky-store";
import { getCurrentUser } from "@/lib/dal";

import { PublishedPosts, type PublishedPost } from "./published-posts";

export const metadata: Metadata = { title: "Published" };

async function PublishedContent() {
  const user = await getCurrentUser();
  const rows = await listPublishedPosts(user.userId, 100);
  const posts: PublishedPost[] = rows.map((r) => ({
    id: r.id,
    text: r.text,
    url: postUrl(r.handle, r.uri),
    createdAt: r.createdAt.toISOString(),
  }));
  return <PublishedPosts posts={posts} />;
}

export default function PublishedPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Published" subtitle="Every post you published from this workspace, in full." />
      <Suspense fallback={<Card className="h-40 animate-pulse" />}>
        <PublishedContent />
      </Suspense>
    </div>
  );
}
