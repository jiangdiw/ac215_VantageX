/**
 * Database connection (PostgreSQL via node-postgres + Drizzle).
 *
 * Two modes, chosen by environment:
 *  - Cloud SQL (default for the team): CLOUD_SQL_INSTANCE=<project:region:instance>, DB_NAME, DB_IAM_USER.
 *    Uses the Cloud SQL Node connector with IAM database auth: no passwords, no IP allowlists.
 *    Locally DB_IAM_USER is your Google email (credentials from `gcloud auth application-default login`);
 *    on Cloud Run it is the runtime service account without the ".gserviceaccount.com" suffix.
 *  - Plain Postgres: DATABASE_URL=postgres://... (e.g. a local postgres:16 container).
 *
 * DB_ROLE (default "vantagex_app") is set on every connection so that tables are owned by the shared
 * role instead of the individual who ran the migration.
 */
import { AuthTypes, Connector, IpAddressTypes } from "@google-cloud/cloud-sql-connector";
import { drizzle, type NodePgDatabase } from "drizzle-orm/node-postgres";
import pg from "pg";

import * as schema from "./schema";

export type Db = NodePgDatabase<typeof schema>;

let dbPromise: Promise<{ db: Db; pool: pg.Pool }> | null = null;
let connector: Connector | null = null;

async function createPool(): Promise<pg.Pool> {
  const role = process.env.DB_ROLE ?? "vantagex_app";
  const common = { max: Number(process.env.DB_POOL_MAX ?? 5), options: role ? `-c role=${role}` : undefined };

  if (process.env.DATABASE_URL) {
    return new pg.Pool({ connectionString: process.env.DATABASE_URL, ...common });
  }
  const instance = process.env.CLOUD_SQL_INSTANCE;
  const user = process.env.DB_IAM_USER;
  if (!instance || !user) {
    throw new Error("Database not configured: set CLOUD_SQL_INSTANCE + DB_IAM_USER (+ DB_NAME), or DATABASE_URL");
  }
  connector = new Connector();
  const clientOpts = await connector.getOptions({
    instanceConnectionName: instance,
    ipType: IpAddressTypes.PUBLIC,
    authType: AuthTypes.IAM,
  });
  return new pg.Pool({ ...clientOpts, user, database: process.env.DB_NAME ?? "vantagex", ...common });
}

/** Lazily connects once per server process. */
export function getDb(): Promise<Db> {
  dbPromise ??= createPool().then((pool) => ({ pool, db: drizzle(pool, { schema }) }));
  return dbPromise.then((x) => x.db);
}

export async function closeDb() {
  if (!dbPromise) return;
  const { pool } = await dbPromise;
  await pool.end();
  connector?.close(); // stops the certificate refresh timers so scripts can exit
  connector = null;
  dbPromise = null;
}

export { schema };
