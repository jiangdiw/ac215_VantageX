/**
 * Encrypts secrets we must be able to read back (a Bluesky app password) with AES-256-GCM.
 * The key is BLUESKY_CREDENTIAL_KEY: 32 random bytes, base64 (`openssl rand -base64 32`). It lives in
 * Secret Manager in the cloud and in the git-ignored .env.local locally, never in the database.
 */
import "server-only";

import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";

const ALGORITHM = "aes-256-gcm";

export function credentialKey(): Buffer {
  const raw = process.env.BLUESKY_CREDENTIAL_KEY;
  if (!raw) throw new Error("BLUESKY_CREDENTIAL_KEY is not set");
  const key = Buffer.from(raw, "base64");
  if (key.length !== 32) throw new Error("BLUESKY_CREDENTIAL_KEY must decode to 32 bytes");
  return key;
}

/** "v1.<iv>.<auth tag>.<ciphertext>", all base64. A fresh random IV per call. */
export function encryptSecret(plain: string, key: Buffer = credentialKey()): string {
  const iv = randomBytes(12);
  const cipher = createCipheriv(ALGORITHM, key, iv);
  const data = Buffer.concat([cipher.update(plain, "utf8"), cipher.final()]);
  return ["v1", iv.toString("base64"), cipher.getAuthTag().toString("base64"), data.toString("base64")].join(".");
}

/** Throws when the value was changed or the key is wrong (GCM authenticates the data). */
export function decryptSecret(token: string, key: Buffer = credentialKey()): string {
  const [version, iv, tag, data] = token.split(".");
  if (version !== "v1" || !iv || !tag || !data) throw new Error("Unrecognized encrypted value");
  const decipher = createDecipheriv(ALGORITHM, key, Buffer.from(iv, "base64"));
  decipher.setAuthTag(Buffer.from(tag, "base64"));
  return Buffer.concat([decipher.update(Buffer.from(data, "base64")), decipher.final()]).toString("utf8");
}
