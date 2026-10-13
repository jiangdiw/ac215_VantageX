import { BookText, Upload } from "lucide-react";
import type { Metadata } from "next";

import { Button, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Source library" };

export default function LibraryPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Source library"
        subtitle="Your papers, screenshots, notes and voice memos. Drafts cite them as evidence."
        action={
          <Button variant="primary" disabled title="Uploads arrive in the next iteration">
            <Upload className="size-4" /> Add material
          </Button>
        }
      />
      <EmptyState
        icon={<BookText className="size-5" />}
        title="No material yet"
        body="Upload a paper or screenshot, or record a note. VantageX separates facts from opinions and asks for missing context before drafting."
      />
    </div>
  );
}
