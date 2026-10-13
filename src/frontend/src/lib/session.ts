import "server-only";

import { cookies } from "next/headers";

import { decodeSession, encodeSession, SESSION_COOKIE, SESSION_TTL_SECONDS, type SessionPayload } from "./session-token";

export async function createSession(payload: SessionPayload) {
  const token = await encodeSession(payload);
  (await cookies()).set(SESSION_COOKIE, token, {
    httpOnly: true,
    secure: process.env.NODE_ENV === "production",
    sameSite: "lax",
    path: "/",
    maxAge: SESSION_TTL_SECONDS,
  });
}

export async function readSession(): Promise<SessionPayload | null> {
  return decodeSession((await cookies()).get(SESSION_COOKIE)?.value);
}

export async function deleteSession() {
  (await cookies()).delete(SESSION_COOKIE);
}
