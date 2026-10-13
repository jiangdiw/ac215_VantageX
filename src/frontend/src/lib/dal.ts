/**
 * Data Access Layer: every server-side read of the current user goes through here,
 * so the auth check cannot be forgotten. Call it inside a <Suspense> boundary
 * (it reads cookies at request time).
 */
import "server-only";

import { redirect } from "next/navigation";
import { cache } from "react";

import { profileStore, type Profile } from "./profile-store";
import { readSession } from "./session";
import type { SessionPayload } from "./session-token";

export type CurrentUser = Pick<SessionPayload, "userId" | "name" | "email" | "workspace" | "method"> & {
  profile: Profile;
};

/** The session, or a redirect to /signin. */
export const verifySession = cache(async (): Promise<SessionPayload> => {
  const session = await readSession();
  if (!session) redirect("/signin");
  return session;
});

/** The signed-in user with their profile (DTO: only fields the UI needs). */
export const getCurrentUser = cache(async (): Promise<CurrentUser> => {
  const session = await verifySession();
  const profile = await profileStore().get(session.userId, session);
  return {
    userId: session.userId,
    name: session.name,
    email: session.email,
    workspace: session.workspace,
    method: session.method,
    profile,
  };
});
