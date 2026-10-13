import { describe, expect, it } from "vitest";

import { decodeSession, encodeSession, sessionKey, type SessionPayload } from "./session-token";

const key = sessionKey("x".repeat(32));
const payload: SessionPayload = { userId: "dev:a@b.co", name: "A", email: "a@b.co", workspace: "personal", method: "dev" };

describe("session token", () => {
  it("round-trips a payload", async () => {
    expect(await decodeSession(await encodeSession(payload, key), key)).toEqual(payload);
  });

  it("rejects missing, tampered and wrongly signed tokens", async () => {
    const token = await encodeSession(payload, key);
    expect(await decodeSession(undefined, key)).toBeNull();
    expect(await decodeSession(token.slice(0, -2) + "xx", key)).toBeNull();
    expect(await decodeSession(token, sessionKey("y".repeat(32)))).toBeNull();
  });

  it("refuses short secrets", () => {
    expect(() => sessionKey("short")).toThrow();
  });
});
