/**
 * Session token encode/decode (HS256 JWT via jose). Pure functions: no cookies, no
 * framework imports, so they run in Server Components, Server Actions, Route Handlers,
 * the proxy and unit tests.
 */
import { jwtVerify, SignJWT } from "jose";
import { z } from "zod";

export const SESSION_COOKIE = "vx_session";
export const SESSION_TTL_SECONDS = 7 * 24 * 60 * 60;

export const SessionPayload = z.object({
  userId: z.string().min(1),
  name: z.string().min(1),
  email: z.email().nullable(),
  workspace: z.enum(["demo", "personal"]),
  method: z.enum(["demo", "dev"]),
});
export type SessionPayload = z.infer<typeof SessionPayload>;

const DEV_FALLBACK_SECRET = "vantagex-dev-only-secret-change-me-0123456789";

export function sessionKey(secret = process.env.SESSION_SECRET): Uint8Array {
  if (!secret) {
    if (process.env.NODE_ENV === "production") {
      throw new Error("SESSION_SECRET must be set in production");
    }
    secret = DEV_FALLBACK_SECRET;
  }
  if (secret.length < 32) {
    throw new Error("SESSION_SECRET must be at least 32 characters");
  }
  return new TextEncoder().encode(secret);
}

export async function encodeSession(payload: SessionPayload, key = sessionKey()): Promise<string> {
  return new SignJWT({ ...payload })
    .setProtectedHeader({ alg: "HS256" })
    .setIssuedAt()
    .setExpirationTime(`${SESSION_TTL_SECONDS}s`)
    .sign(key);
}

/** Returns the payload, or null for a missing, expired, tampered or malformed token. */
export async function decodeSession(token: string | undefined, key = sessionKey()): Promise<SessionPayload | null> {
  if (!token) return null;
  try {
    const { payload } = await jwtVerify(token, key, { algorithms: ["HS256"] });
    const parsed = SessionPayload.safeParse(payload);
    return parsed.success ? parsed.data : null;
  } catch {
    return null;
  }
}
