import { describe, expect, it } from "vitest";

import { decryptSecret, encryptSecret } from "./credential-crypto";

const KEY = Buffer.alloc(32, 7);

describe("credential encryption", () => {
  // Unit test: a secret round-trips, and the stored form does not contain the plain text.
  // Why: the app password must be readable for publishing but never visible in the database.
  it("round-trips without storing the plain text", () => {
    const token = encryptSecret("abcd-efgh-ijkl-mnop", KEY);
    expect(token).not.toContain("abcd-efgh");
    expect(decryptSecret(token, KEY)).toBe("abcd-efgh-ijkl-mnop");
  });

  // Unit test: each encryption uses a fresh IV, so the same password gives different stored values.
  // Why: equal passwords must not be recognisable in the database.
  it("uses a fresh IV for every value", () => {
    expect(encryptSecret("same", KEY)).not.toBe(encryptSecret("same", KEY));
  });

  // Unit test: a changed value or another key fails to decrypt instead of returning garbage.
  // Why: GCM authentication stops a tampered row from being used as a password.
  it("rejects tampering and a wrong key", () => {
    const token = encryptSecret("secret-value", KEY);
    const [version, iv, tag, data] = token.split(".");
    const flipped = Buffer.from(data, "base64");
    flipped[0] ^= 1;
    expect(() => decryptSecret([version, iv, tag, flipped.toString("base64")].join("."), KEY)).toThrow();
    expect(() => decryptSecret(token, Buffer.alloc(32, 9))).toThrow();
  });

  // Unit test: the key must be configured as 32 base64-decoded bytes.
  // Why: a missing or short key must fail loudly rather than encrypt with a weak key.
  it("requires a 32-byte key in the environment", () => {
    const saved = process.env.BLUESKY_CREDENTIAL_KEY;
    try {
      delete process.env.BLUESKY_CREDENTIAL_KEY;
      expect(() => encryptSecret("x")).toThrow("BLUESKY_CREDENTIAL_KEY is not set");
      process.env.BLUESKY_CREDENTIAL_KEY = Buffer.alloc(16).toString("base64");
      expect(() => encryptSecret("x")).toThrow("must decode to 32 bytes");
      process.env.BLUESKY_CREDENTIAL_KEY = KEY.toString("base64");
      expect(decryptSecret(encryptSecret("x"))).toBe("x");
    } finally {
      if (saved === undefined) delete process.env.BLUESKY_CREDENTIAL_KEY;
      else process.env.BLUESKY_CREDENTIAL_KEY = saved;
    }
  });
});
