import type { Metadata } from "next";

import { PageHeader } from "@/components/ui";

import { LibraryPanel } from "./library-panel";

export const metadata: Metadata = { title: "Source library" };

export default function LibraryPage() {
  return (
    <div className="space-y-8">
      <PageHeader
        eyebrow="Step 1 · Your evidence"
        title="Source library"
        subtitle="Papers, results and notes your drafts can cite. Facts in a draft come from here or from your idea, never from other people's posts."
      />
      <LibraryPanel />
    </div>
  );
}
