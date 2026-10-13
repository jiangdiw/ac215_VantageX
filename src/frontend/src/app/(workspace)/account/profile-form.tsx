"use client";

import { useActionState } from "react";

import { updateProfile } from "@/app/actions/account";
import { Button, Input, Label, Select, Spinner, Textarea } from "@/components/ui";
import type { Profile } from "@/lib/profile-store";

const NICHE_LABELS: Record<Profile["niche"], string> = {
  ai_ml_research: "AI / ML research",
  product: "Product management",
  indie_builder: "Independent builder",
  other: "Other",
};

export function ProfileForm({ profile, readOnly }: { profile: Profile; readOnly: boolean }) {
  const [state, action, pending] = useActionState(updateProfile, undefined);
  return (
    <form action={action} className="space-y-5">
      <fieldset disabled={readOnly || pending} className="grid gap-5 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="displayName">Display name</Label>
          <Input id="displayName" name="displayName" defaultValue={profile.displayName} required maxLength={60} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="xHandle">X handle</Label>
          <Input id="xHandle" name="xHandle" defaultValue={profile.xHandle} placeholder="@yourhandle" maxLength={16} />
        </div>
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="niche">Niche</Label>
          <Select id="niche" name="niche" defaultValue={profile.niche}>
            {Object.entries(NICHE_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </Select>
        </div>
        <div className="space-y-1.5 sm:col-span-2">
          <Label htmlFor="topics">What you post about</Label>
          <Textarea
            id="topics"
            name="topics"
            rows={3}
            maxLength={280}
            defaultValue={profile.topics}
            placeholder="e.g. LLM evaluation, open models, post-training"
          />
        </div>
      </fieldset>
      <div className="flex items-center gap-3">
        <Button type="submit" variant="primary" disabled={readOnly || pending}>
          {pending && <Spinner />} Save profile
        </Button>
        {readOnly && <span className="text-sm text-subtle">The demo workspace is read-only.</span>}
        {state?.ok && <span className="text-sm text-success">Saved</span>}
        {state?.error && (
          <span role="alert" className="text-sm text-danger">
            {state.error}
          </span>
        )}
      </div>
    </form>
  );
}
