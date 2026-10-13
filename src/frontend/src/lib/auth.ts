/**
 * Better Auth configuration: email + password and Google sign-in, sessions in Postgres.
 *
 * Account model: one `user` row, one `account` row per sign-in method
 * (providerId "credential" for email + password, "google" for Google).
 *  - Email user -> "Connect Google" on the Account page (linkSocial) adds a google account row.
 *  - Google user -> "Set a password" (setPassword) adds a credential row, so both methods work.
 *  - Google sign-in never auto-links into an existing email account whose email is unverified
 *    (Better Auth default), which prevents pre-registration takeover. Users link explicitly instead.
 */
import { betterAuth } from "better-auth";
import { drizzleAdapter } from "better-auth/adapters/drizzle";
import { nextCookies } from "better-auth/next-js";

import { getDb, type Db } from "@/db";
import { authSchema } from "@/db/schema";

export const DEMO_EMAIL = process.env.DEMO_USER_EMAIL ?? "demo@vantagex.app";

export function googleEnabled() {
  return Boolean(process.env.GOOGLE_CLIENT_ID && process.env.GOOGLE_CLIENT_SECRET);
}

export function makeAuth(db: Db) {
  return betterAuth({
    appName: "VantageX",
    baseURL: process.env.BETTER_AUTH_URL,
    secret: process.env.BETTER_AUTH_SECRET,
    database: drizzleAdapter(db, { provider: "pg", schema: authSchema }),
    emailAndPassword: {
      enabled: true,
      minPasswordLength: 10,
      autoSignIn: true,
    },
    socialProviders: googleEnabled()
      ? {
          google: {
            clientId: process.env.GOOGLE_CLIENT_ID as string,
            clientSecret: process.env.GOOGLE_CLIENT_SECRET as string,
            prompt: "select_account",
          },
        }
      : {},
    account: {
      accountLinking: {
        enabled: true,
        // Explicit linking from the Account page may use a different Google email (e.g. personal Gmail).
        allowDifferentEmails: true,
      },
    },
    session: {
      expiresIn: 60 * 60 * 24 * 7,
      cookieCache: { enabled: true, maxAge: 5 * 60 },
    },
    plugins: [nextCookies()], // must stay last: lets Server Actions set auth cookies
  });
}

export type Auth = ReturnType<typeof makeAuth>;

let authPromise: Promise<Auth> | null = null;

/** The auth instance; created on first use because the DB connects asynchronously. */
export function getAuth(): Promise<Auth> {
  authPromise ??= getDb().then(makeAuth);
  return authPromise;
}
