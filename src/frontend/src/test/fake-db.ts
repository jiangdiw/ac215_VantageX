/**
 * An in-memory stand-in for the Drizzle database used by server-code tests: no connection, no SQL is run.
 *
 * Every query a test's code builds (db.select(...).from(...).where(...), db.insert(...).values(...), ...) is
 * recorded with its method calls, and awaiting it yields the next result the test queued, in the order the
 * queries are created. `whereSql` renders a recorded WHERE condition to SQL text + parameters, so tests can
 * check owner scoping (user_id = ...) and permission filters without a database.
 */
import { PgDialect } from "drizzle-orm/pg-core";
import type { SQL } from "drizzle-orm";

/** One method call on a query builder, e.g. { method: "where", args: [condition] }. */
export type Call = { method: string; args: unknown[] };

/** One query a test's code built: the first call names it (select, insert, update, delete). */
export type Query = { calls: Call[] };

/** The fake database, the queries built against it so far, and helpers to inspect them. */
export type FakeDb = {
  db: unknown;
  queries: Query[];
  /** The args of the first `method` call on query `index`. */
  args: (index: number, method: string) => unknown[];
  /** The WHERE condition of query `index` as SQL text and bound parameters. */
  whereSql: (index: number) => { sql: string; params: unknown[] };
};

const dialect = new PgDialect();

/**
 * Builds a fake Drizzle database. `results[i]` is what the i-th query built resolves to when awaited; a query
 * with no queued result rejects, so a test notices an unexpected database call.
 */
export function fakeDb(results: unknown[]): FakeDb {
  const queries: Query[] = [];

  /** A chainable, awaitable query builder that records every call made on it. */
  function chain(first: Call): unknown {
    const query: Query = { calls: [first] };
    const index = queries.push(query) - 1;
    const outcome: Promise<unknown> =
      index < results.length
        ? Promise.resolve(results[index])
        : Promise.reject(new Error(`fake db: no result queued for query ${index} (${first.method})`));
    // Avoid an unhandled-rejection warning for queries the code never awaits.
    outcome.catch(() => undefined);
    const builder: unknown = new Proxy(
      {},
      {
        get(_target, prop) {
          if (prop === "then") return (ok: (v: unknown) => unknown, fail: (e: unknown) => unknown) => outcome.then(ok, fail);
          if (typeof prop === "symbol") return undefined;
          return (...args: unknown[]) => {
            query.calls.push({ method: prop, args });
            return builder;
          };
        },
      },
    );
    return builder;
  }

  const db = new Proxy(
    {},
    {
      get(_target, prop) {
        if (typeof prop === "symbol" || prop === "then") return undefined;
        return (...args: unknown[]) => chain({ method: prop, args });
      },
    },
  );

  /** The args of the first call named `method` on query `index`; throws when there is none. */
  function args(index: number, method: string): unknown[] {
    const call = queries[index]?.calls.find((c) => c.method === method);
    if (!call) throw new Error(`fake db: query ${index} has no ${method}() call`);
    return call.args;
  }

  /** Renders the WHERE condition of query `index` with the Postgres dialect. */
  function whereSql(index: number): { sql: string; params: unknown[] } {
    const query = dialect.sqlToQuery(args(index, "where")[0] as SQL);
    return { sql: query.sql, params: query.params };
  }

  return { db, queries, args, whereSql };
}
