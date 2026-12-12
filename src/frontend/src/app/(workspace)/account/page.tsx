import { LogOut } from "lucide-react";
import type { Metadata } from "next";
import { headers } from "next/headers";
import { Suspense } from "react";

import { signOut } from "@/app/actions/auth";
import { Badge, Button, Card, PageHeader } from "@/components/ui";
import { getAuth, googleEnabled } from "@/lib/auth";
import { getCurrentUser } from "@/lib/dal";

import { BlueskyForm } from "./bluesky-form";
import { ProfileForm } from "./profile-form";
import { SignInMethods } from "./sign-in-methods";

export const metadata: Metadata = { title: "Account" };

async function AccountDetails() {
  const user = await getCurrentUser();
  const auth = await getAuth();
  const accounts = await auth.api.listUserAccounts({ headers: await headers() });
  const providers = new Set(accounts.map((a) => a.providerId));
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
      <div className="space-y-6">
        <Card className="p-6">
          <h2 className="font-medium">Profile</h2>
          <p className="mt-1 text-sm text-muted">Used to pick peer accounts and to match your voice.</p>
          <div className="mt-6">
            <ProfileForm profile={user.profile} readOnly={user.isDemo} />
          </div>
        </Card>
        {!user.isDemo && (
          <Card className="p-6">
            <h2 className="font-medium">Sign-in methods</h2>
            <p className="mt-1 text-sm text-muted">Use Google, your email and password, or both.</p>
            <div className="mt-6">
              <SignInMethods
                hasPassword={providers.has("credential")}
                hasGoogle={providers.has("google")}
                googleAvailable={googleEnabled()}
              />
            </div>
          </Card>
        )}
        {!user.isDemo && (
          <Card className="p-6">
            <h2 className="font-medium">Bluesky publishing</h2>
            <p className="mt-1 text-sm text-muted">The Bluesky account that posts the drafts you publish from this workspace.</p>
            <div className="mt-6">
              <BlueskyForm />
            </div>
          </Card>
        )}
      </div>
      <div className="space-y-4">
        <Card className="space-y-3 p-5 text-sm">
          <h2 className="font-medium">Session</h2>
          <div className="flex justify-between gap-4">
            <span className="text-muted">Workspace</span>
            <Badge>{user.isDemo ? "Demo" : "Personal"}</Badge>
          </div>
          <div className="flex justify-between gap-4">
            <span className="text-muted">Email</span>
            <span className="truncate">{user.email}</span>
          </div>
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
      <PageHeader title="Account" subtitle="Your profile, sign-in methods and workspace." />
      <Suspense fallback={<Card className="h-80 animate-pulse" />}>
        <AccountDetails />
      </Suspense>
    </div>
  );
}
