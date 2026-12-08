import { describe, expect, it } from "vitest";

import { GET } from "./route";

// GET /api/health: the liveness probe. Unit test.
describe("GET /api/health", () => {
  // Unit test: GET answers 200 with {status: "ok"} and needs no session or database.
  // Why: Cloud Run / Kubernetes restart the container when the probe fails, so it must not depend on anything.
  it("reports ok", async () => {
    const res = GET();
    expect(res.status).toBe(200);
    expect(await res.json()).toEqual({ status: "ok" });
  });
});
