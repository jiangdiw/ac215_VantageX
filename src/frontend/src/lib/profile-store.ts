/**
 * User profile storage behind a small interface, so the backing store can change
 * (JSON file for local development now; Firestore planned for Cloud Run) without
 * touching pages or actions.
 */
import "server-only";

import { mkdir, readFile, rename, writeFile } from "node:fs/promises";
import path from "node:path";
import { z } from "zod";

import type { SessionPayload } from "./session-token";

export const NICHES = ["ai_ml_research", "product", "indie_builder", "other"] as const;

export const ProfileInput = z.object({
  displayName: z.string().trim().min(1, "Enter a display name").max(60),
  xHandle: z
    .string()
    .trim()
    .transform((v) => v.replace(/^@/, ""))
    .refine((v) => v === "" || /^[A-Za-z0-9_]{1,15}$/.test(v), "Use 1-15 letters, numbers or underscores"),
  niche: z.enum(NICHES),
  topics: z.string().trim().max(280),
});
export type ProfileInput = z.infer<typeof ProfileInput>;

export type Profile = ProfileInput & { updatedAt: string | null };

export interface ProfileStore {
  get(userId: string, session: SessionPayload): Promise<Profile>;
  save(userId: string, input: ProfileInput): Promise<Profile>;
}

function defaultProfile(session: SessionPayload): Profile {
  return {
    displayName: session.name,
    xHandle: session.workspace === "demo" ? "vantagex_demo" : "",
    niche: "ai_ml_research",
    topics: "",
    updatedAt: null,
  };
}

/** Profiles in one JSON file. Fine for local development; not for multi-instance deployments. */
class FileProfileStore implements ProfileStore {
  constructor(private readonly file: string) {}

  private async readAll(): Promise<Record<string, Profile>> {
    try {
      return JSON.parse(await readFile(this.file, "utf8"));
    } catch {
      return {};
    }
  }

  async get(userId: string, session: SessionPayload): Promise<Profile> {
    return (await this.readAll())[userId] ?? defaultProfile(session);
  }

  async save(userId: string, input: ProfileInput): Promise<Profile> {
    const all = await this.readAll();
    const profile: Profile = { ...input, updatedAt: new Date().toISOString() };
    all[userId] = profile;
    await mkdir(path.dirname(this.file), { recursive: true });
    const tmp = `${this.file}.tmp`;
    await writeFile(tmp, JSON.stringify(all, null, 2));
    await rename(tmp, this.file); // atomic replace
    return profile;
  }
}

let store: ProfileStore | null = null;

export function profileStore(): ProfileStore {
  store ??= new FileProfileStore(process.env.PROFILE_STORE_PATH ?? path.join(process.cwd(), ".data", "profiles.json"));
  return store;
}
