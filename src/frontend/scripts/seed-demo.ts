/**
 * Create (or update the password of) the shared, read-only demo account used by
 * "Open the demo workspace". Writes the same rows Better Auth's email sign-up creates
 * (user + "credential" account with a Better Auth password hash), without needing a request context.
 * Usage: npm run db:seed   (needs DEMO_USER_PASSWORD and the DB settings in .env.local)
 */
import { randomUUID } from "node:crypto";

import { hashPassword } from "better-auth/crypto";
import { and, eq } from "drizzle-orm";

import { closeDb, getDb } from "../src/db";
import { account, profile, user } from "../src/db/schema";

const DEMO_EMAIL = process.env.DEMO_USER_EMAIL ?? "demo@vantagex.app";

async function main() {
  const password = process.env.DEMO_USER_PASSWORD;
  if (!password || password.length < 10) throw new Error("DEMO_USER_PASSWORD must be set (>= 10 characters)");
  const db = await getDb();
  const hash = await hashPassword(password);

  const [existing] = await db.select({ id: user.id }).from(user).where(eq(user.email, DEMO_EMAIL)).limit(1);
  const userId = existing?.id ?? randomUUID();
  if (!existing) {
    await db.insert(user).values({ id: userId, name: "Demo researcher", email: DEMO_EMAIL, emailVerified: true });
    console.log(`[seed] created demo user ${DEMO_EMAIL}`);
  }
  const [cred] = await db
    .select({ id: account.id })
    .from(account)
    .where(and(eq(account.userId, userId), eq(account.providerId, "credential")))
    .limit(1);
  if (cred) {
    await db.update(account).set({ password: hash }).where(eq(account.id, cred.id));
  } else {
    await db.insert(account).values({ id: randomUUID(), userId, accountId: userId, providerId: "credential", password: hash });
  }
  await db
    .insert(profile)
    .values({ userId, displayName: "Demo researcher", xHandle: "vantagex_demo", niche: "ai_ml_research", topics: "LLM evaluation, open models" })
    .onConflictDoNothing();
  console.log("[seed] demo account ready");
  await closeDb();
}

main().catch((err) => {
  console.error("[seed] failed:", err);
  process.exit(1);
});
