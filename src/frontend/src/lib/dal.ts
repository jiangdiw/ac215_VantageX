/**
 * Data Access Layer: every server-side read of the current user goes through here,
 * so the auth check cannot be forgotten. Call it inside a <Suspense> boundary
 * (it reads request headers).
 */
import "server-only";

import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import { DEMO_EMAIL, getAuth } from "./auth";
import { getProfile, type Profile } from "./profile-store";

export type SessionUser = { userId: string; name: string; email: string; isDemo: boolean };

export type CurrentUser = SessionUser & { profile: Profile };

/** The signed-in user, or null. For Route Handlers that answer 401 instead of redirecting. */
export const readSession = cache(async (): Promise<SessionUser | null> => {
  // Read the request first: it marks the caller dynamic, so prerendering stops here and never
  // touches the database at build time.
  const requestHeaders = await headers();
  const auth = await getAuth();
  const session = await auth.api.getSession({ headers: requestHeaders });
  if (!session) return null;
  const { id, name, email } = session.user;
  return { userId: id, name, email, isDemo: email === DEMO_EMAIL };
});

/** The signed-in user, or a redirect to /signin. */
export const verifySession = cache(async (): Promise<SessionUser> => {
  const user = await readSession();
  if (!user) redirect("/signin");
  return user;
});

/** The signed-in user with their profile (DTO: only fields the UI needs). */
export const getCurrentUser = cache(async (): Promise<CurrentUser> => {
  const user = await verifySession();
  return { ...user, profile: await getProfile(user.userId, user.name) };
});
