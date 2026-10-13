/**
 * Run scripts/db-bootstrap.sql as the `postgres` admin through the Cloud SQL connector.
 * The admin password is read from Secret Manager by the caller and passed in DB_ADMIN_PASSWORD:
 *
 *   DB_ADMIN_PASSWORD="$(gcloud secrets versions access latest --secret=vantagex-db-postgres-password)" npm run db:bootstrap
 */
import { readFileSync } from "node:fs";
import path from "node:path";

import { Connector, IpAddressTypes } from "@google-cloud/cloud-sql-connector";
import pg from "pg";

async function main() {
  const instance = process.env.CLOUD_SQL_INSTANCE;
  const password = process.env.DB_ADMIN_PASSWORD;
  if (!instance || !password) throw new Error("CLOUD_SQL_INSTANCE and DB_ADMIN_PASSWORD are required");
  const connector = new Connector();
  const opts = await connector.getOptions({ instanceConnectionName: instance, ipType: IpAddressTypes.PUBLIC });
  const client = new pg.Client({ ...opts, user: "postgres", password, database: process.env.DB_NAME ?? "vantagex" });
  await client.connect();
  try {
    await client.query(readFileSync(path.join(__dirname, "db-bootstrap.sql"), "utf8"));
    const { rows } = await client.query(
      `SELECT m.rolname AS member FROM pg_auth_members a
         JOIN pg_roles r ON r.oid = a.roleid JOIN pg_roles m ON m.oid = a.member
        WHERE r.rolname = 'vantagex_app' ORDER BY 1`,
    );
    console.log("[bootstrap] vantagex_app members:", rows.map((r) => r.member).join(", "));
  } finally {
    await client.end();
    connector.close();
  }
}

main().catch((err) => {
  console.error("[bootstrap] failed:", err.message);
  process.exit(1);
});
