/**
 * Apply pending migrations from ./drizzle to the configured database.
 * Usage: npm run db:migrate   (reads .env.local; same DB settings as the app)
 */
import { migrate } from "drizzle-orm/node-postgres/migrator";

import { closeDb, getDb } from "../src/db";

async function main() {
  const db = await getDb();
  await migrate(db, { migrationsFolder: "./drizzle" });
  console.log("[migrate] database is up to date");
  await closeDb();
}

main().catch((err) => {
  console.error("[migrate] failed:", err);
  process.exit(1);
});
