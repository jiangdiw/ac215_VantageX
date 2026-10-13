import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";

import { RetrievalPanel } from "./retrieval-panel";

export const metadata: Metadata = { title: "Ideas and drafts" };

export default function IdeasPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Ideas and drafts"
        subtitle="Check an idea against what resonated with researchers in your niche."
      />
      <RetrievalPanel />
    </div>
  );
}
