import { defineConfig } from "drizzle-kit";

// Used by `npm run db:generate` only (diffs schema.ts against previous migrations; no DB access).
// Migrations are applied by scripts/migrate.ts, which connects through the Cloud SQL connector.
export default defineConfig({
  dialect: "postgresql",
  schema: "./src/db/schema.ts",
  out: "./drizzle",
});
