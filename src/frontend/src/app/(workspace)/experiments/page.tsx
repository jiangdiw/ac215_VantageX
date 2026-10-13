import { FlaskConical } from "lucide-react";
import type { Metadata } from "next";

import { ButtonLink, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Experiments" };

export default function ExperimentsPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Experiments" subtitle="Hypotheses you are testing, with expected and observed outcomes." />
      <EmptyState
        icon={<FlaskConical className="size-5" />}
        title="No experiments yet"
        body="When you publish a post from an idea, its hypothesis and measurement window show up here."
        action={
          <ButtonLink href="/ideas" variant="secondary">
            Start from an idea
          </ButtonLink>
        }
      />
    </div>
  );
}
