import { LogOut } from "lucide-react";
import type { Metadata } from "next";
import { Suspense } from "react";

import { signOut } from "@/app/actions/auth";
import { Badge, Button, Card, PageHeader } from "@/components/ui";
import { getCurrentUser } from "@/lib/dal";

import { ProfileForm } from "./profile-form";

export const metadata: Metadata = { title: "Account" };

async function AccountDetails() {
  const user = await getCurrentUser();
  const readOnly = user.workspace === "demo";
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <Card className="p-6">
        <h2 className="font-medium">Profile</h2>
        <p className="mt-1 text-sm text-muted">Used to pick peer accounts and to match your voice.</p>
        <div className="mt-6">
          <ProfileForm profile={user.profile} readOnly={readOnly} />
        </div>
      </Card>
      <div className="space-y-4">
        <Card className="space-y-3 p-5 text-sm">
          <h2 className="font-medium">Session</h2>
          <div className="flex justify-between gap-4">
            <span className="text-muted">Workspace</span>
            <Badge>{readOnly ? "Demo" : "Personal"}</Badge>
          </div>
          <div className="flex justify-between gap-4">
            <span className="text-muted">Signed in with</span>
            <span>{user.method === "demo" ? "Demo access" : "Email (development)"}</span>
          </div>
          {user.email && (
            <div className="flex justify-between gap-4">
              <span className="text-muted">Email</span>
              <span className="truncate">{user.email}</span>
            </div>
          )}
        </Card>
        <form action={signOut}>
          <Button type="submit" variant="secondary" className="w-full">
            <LogOut className="size-4" /> Sign out
          </Button>
        </form>
      </div>
    </div>
  );
}

export default function AccountPage() {
  return (
    <div className="space-y-6">
      <PageHeader title="Account" subtitle="Your profile and workspace." />
      <Suspense fallback={<Card className="h-80 animate-pulse" />}>
        <AccountDetails />
      </Suspense>
    </div>
  );
}
