/**
 * Application database schema (PostgreSQL, Drizzle). Column names are snake_case.
 * Auth tables (user, session, account, verification) follow Better Auth's core schema;
 * app tables hang off user.id. Change this file, then `npm run db:generate` to create a migration.
 */
import { boolean, index, integer, jsonb, pgTable, real, text, timestamp, uuid } from "drizzle-orm/pg-core";

const createdAt = () => timestamp("created_at", { withTimezone: true }).defaultNow().notNull();
const updatedAt = () =>
  timestamp("updated_at", { withTimezone: true })
    .defaultNow()
    .$onUpdate(() => new Date())
    .notNull();

// ---------------------------------------------------------------- auth (Better Auth)

export const user = pgTable("user", {
  id: text("id").primaryKey(),
  name: text("name").notNull(),
  email: text("email").notNull().unique(),
  emailVerified: boolean("email_verified").default(false).notNull(),
  image: text("image"),
  createdAt: createdAt(),
  updatedAt: updatedAt(),
});

export const session = pgTable(
  "session",
  {
    id: text("id").primaryKey(),
    expiresAt: timestamp("expires_at", { withTimezone: true }).notNull(),
    token: text("token").notNull().unique(),
    createdAt: createdAt(),
    updatedAt: updatedAt(),
    ipAddress: text("ip_address"),
    userAgent: text("user_agent"),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
  },
  (t) => [index("session_user_id_idx").on(t.userId)],
);

/** One row per sign-in method: providerId "credential" (email + password) or "google". */
export const account = pgTable(
  "account",
  {
    id: text("id").primaryKey(),
    accountId: text("account_id").notNull(),
    providerId: text("provider_id").notNull(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    accessToken: text("access_token"),
    refreshToken: text("refresh_token"),
    idToken: text("id_token"),
    accessTokenExpiresAt: timestamp("access_token_expires_at", { withTimezone: true }),
    refreshTokenExpiresAt: timestamp("refresh_token_expires_at", { withTimezone: true }),
    scope: text("scope"),
    password: text("password"),
    createdAt: createdAt(),
    updatedAt: updatedAt(),
  },
  (t) => [index("account_user_id_idx").on(t.userId)],
);

export const verification = pgTable(
  "verification",
  {
    id: text("id").primaryKey(),
    identifier: text("identifier").notNull(),
    value: text("value").notNull(),
    expiresAt: timestamp("expires_at", { withTimezone: true }).notNull(),
    createdAt: createdAt(),
    updatedAt: updatedAt(),
  },
  (t) => [index("verification_identifier_idx").on(t.identifier)],
);

// ---------------------------------------------------------------- app

export const profile = pgTable("profile", {
  userId: text("user_id")
    .primaryKey()
    .references(() => user.id, { onDelete: "cascade" }),
  displayName: text("display_name").notNull(),
  xHandle: text("x_handle").notNull().default(""),
  niche: text("niche").notNull().default("ai_ml_research"),
  topics: text("topics").notNull().default(""),
  updatedAt: updatedAt(),
});

/** Every retrieval a user runs, with the exact results shown (evidence must be reproducible). */
export const retrievalRun = pgTable(
  "retrieval_run",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    query: text("query").notNull(),
    k: integer("k").notNull(),
    mode: text("mode").notNull(), // live | demo
    dataVersion: text("data_version").notNull(),
    knnValue: real("knn_value"),
    results: jsonb("results").notNull(),
    createdAt: createdAt(),
  },
  (t) => [index("retrieval_run_user_id_idx").on(t.userId, t.createdAt)],
);

/** Every draft generation request and the candidates returned. */
export const draftRun = pgTable(
  "draft_run",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    idea: text("idea").notNull(),
    mode: text("mode").notNull(), // live | demo
    model: text("model"),
    dataVersion: text("data_version"),
    request: jsonb("request").notNull(),
    drafts: jsonb("drafts").notNull(),
    createdAt: createdAt(),
  },
  (t) => [index("draft_run_user_id_idx").on(t.userId, t.createdAt)],
);

/**
 * The user's own sources: pasted notes and the text of PDFs (the file itself is not kept).
 * Drafts give Claude the text of the sources the user picks; "internal" sources are never sent.
 */
export const material = pgTable(
  "material",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    title: text("title").notNull(),
    kind: text("kind").notNull(), // text (a note) | pdf
    /** "note.md" for a note, otherwise the PDF's file name. */
    source: text("source").notNull(),
    /** The link a PDF was fetched from, when it came from "Paste a link". */
    sourceUrl: text("source_url"),
    permission: text("permission").notNull().default("publishable"), // publishable | internal
    content: text("content").notNull(),
    chars: integer("chars").notNull(),
    pages: integer("pages"),
    /** The text was cut at the per-source limit when it was saved. */
    truncated: boolean("truncated").notNull().default(false),
    createdAt: createdAt(),
  },
  (t) => [index("material_user_id_idx").on(t.userId, t.createdAt)],
);

/**
 * The user's Bluesky account for publishing. The app password is stored encrypted (AES-256-GCM, see
 * lib/credential-crypto.ts, key in BLUESKY_CREDENTIAL_KEY); the handle and DID are plain.
 */
export const blueskyAccount = pgTable("bluesky_account", {
  userId: text("user_id")
    .primaryKey()
    .references(() => user.id, { onDelete: "cascade" }),
  handle: text("handle").notNull(),
  did: text("did").notNull(),
  appPasswordEnc: text("app_password_enc").notNull(),
  createdAt: createdAt(),
  updatedAt: updatedAt(),
});

/** Every post published to Bluesky from the workspace. Attached media is sent to Bluesky and not kept here. */
export const publishedPost = pgTable(
  "published_post",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    handle: text("handle").notNull(),
    text: text("text").notNull(),
    uri: text("uri").notNull(),
    cid: text("cid").notNull(),
    mediaCount: integer("media_count").notNull().default(0),
    createdAt: createdAt(),
  },
  (t) => [index("published_post_user_id_idx").on(t.userId, t.createdAt)],
);

/** Drafts the user chose to keep, to publish later from the Ideas page. */
export const savedDraft = pgTable(
  "saved_draft",
  {
    id: uuid("id").primaryKey().defaultRandom(),
    userId: text("user_id")
      .notNull()
      .references(() => user.id, { onDelete: "cascade" }),
    idea: text("idea").notNull().default(""),
    text: text("text").notNull(),
    createdAt: createdAt(),
  },
  (t) => [index("saved_draft_user_id_idx").on(t.userId, t.createdAt)],
);

export const authSchema = { user, session, account, verification };
