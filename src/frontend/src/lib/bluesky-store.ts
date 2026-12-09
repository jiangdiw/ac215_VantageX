/**
 * Database access for the Bluesky connection and the publish history. The app password is encrypted before
 * it is written and decrypted only inside publish.ts; no read here returns it to the browser.
 */
import "server-only";

import { eq } from "drizzle-orm";

import { getDb } from "@/db";
import { blueskyAccount, publishedPost } from "@/db/schema";

import { decryptSecret, encryptSecret } from "./credential-crypto";

export type BlueskyStatus = { connected: boolean; handle: string | null };

export async function getBlueskyStatus(userId: string): Promise<BlueskyStatus> {
  const db = await getDb();
  const [row] = await db
    .select({ handle: blueskyAccount.handle })
    .from(blueskyAccount)
    .where(eq(blueskyAccount.userId, userId))
    .limit(1);
  return row ? { connected: true, handle: row.handle } : { connected: false, handle: null };
}

/** Handle, DID and the decrypted app password, for publishing only. */
export async function getBlueskyCredentials(userId: string): Promise<{ handle: string; did: string; appPassword: string } | null> {
  const db = await getDb();
  const [row] = await db
    .select({ handle: blueskyAccount.handle, did: blueskyAccount.did, appPasswordEnc: blueskyAccount.appPasswordEnc })
    .from(blueskyAccount)
    .where(eq(blueskyAccount.userId, userId))
    .limit(1);
  if (!row) return null;
  return { handle: row.handle, did: row.did, appPassword: decryptSecret(row.appPasswordEnc) };
}

/** Saves (or replaces) the user's connection. The password is encrypted here, before it reaches the database. */
export async function saveBlueskyAccount(userId: string, account: { handle: string; did: string; appPassword: string }) {
  const db = await getDb();
  const appPasswordEnc = encryptSecret(account.appPassword);
  await db
    .insert(blueskyAccount)
    .values({ userId, handle: account.handle, did: account.did, appPasswordEnc })
    .onConflictDoUpdate({
      target: blueskyAccount.userId,
      set: { handle: account.handle, did: account.did, appPasswordEnc, updatedAt: new Date() },
    });
}

export async function deleteBlueskyAccount(userId: string) {
  const db = await getDb();
  await db.delete(blueskyAccount).where(eq(blueskyAccount.userId, userId));
}

export async function recordPublishedPost(row: {
  userId: string;
  handle: string;
  text: string;
  uri: string;
  cid: string;
  mediaCount: number;
}) {
  const db = await getDb();
  await db.insert(publishedPost).values(row);
}
