/**
 * Frontend half of the cross-component tests (tests/cross_component/test_cross_component.py starts the real
 * trend API and ML API, then runs this file with their addresses in CROSS_* environment variables).
 *
 * The web app's own server-side clients and zod contracts are pointed at the running services, so these tests fail
 * if the Python APIs and the TypeScript contracts drift apart. Without the CROSS_* variables (a normal
 * `npm test` run) every test here is skipped.
 */
import { afterEach, describe, expect, it } from "vitest";

import { DraftResponse } from "@/lib/drafts-contract";
import { retrieve } from "@/lib/retrieval";
import { getTrendSuggestions, resetTrendCache } from "@/lib/trends";

const TREND_API = process.env.CROSS_TREND_API_URL;
const ML_API = process.env.CROSS_ML_API_URL;

/** Reads a JSON value the Python orchestrator computed from the real upstream output (trends.json, ingest report). */
function expected<T>(name: string): T {
  const raw = process.env[name];
  if (!raw) throw new Error(`${name} is not set; run tests/cross_component/test_cross_component.py`);
  return JSON.parse(raw) as T;
}

// Integration (cross-component): trend model output -> trend API -> the web app's trend client.
describe.skipIf(!TREND_API)("trend model -> trend API -> frontend trend client", () => {
  afterEach(() => resetTrendCache());

  // Integration (cross-component) test: getTrendSuggestions() against the live trend API returns the top names
  // of the trends.json the trend model wrote, in rank order, for the week the model scored.
  // Why: this is the trend row on the Ideas page; it only works if the model's file format, the API's response
  // and the frontend's zod contract all agree.
  it("shows the model's top-ranked names, in order, for the scored week", async () => {
    const got = await getTrendSuggestions({ baseUrl: TREND_API });
    expect(got.mode).toBe("live");
    expect(got.as_of_week).toBe(expected<string>("CROSS_EXPECTED_AS_OF"));
    expect(got.items.map((s) => s.name)).toEqual(expected<string[]>("CROSS_EXPECTED_TOP_NAMES"));
    for (const s of got.items) {
      expect(s.score).toBeGreaterThan(0);
      expect(s.score).toBeLessThanOrEqual(1);
    }
  });
});

// Integration (cross-component): ingest -> Chroma -> ML API -> the web app's retrieval client and draft contract.
describe.skipIf(!ML_API)("ingest -> Chroma -> ML API -> frontend clients", () => {
  // Integration (cross-component) test: the web app's retrieve() client calls the live ML API and gets the
  // posts that the ingest job indexed, parsed by the frontend contract, with authors anonymized.
  // Why: "Find similar posts" depends on ingest's metadata, the API's response model and the frontend's zod schema
  // matching; each side's own tests use hand-written copies of the other side's format.
  it("finds the indexed posts through the frontend retrieval client", async () => {
    process.env.BACKEND_URL = ML_API;
    try {
      const res = await retrieve({ query: expected<string>("CROSS_QUERY"), k: 3 });
      expect(res.mode).toBe("live");
      expect(res.data_version).toBe(expected<string>("CROSS_EXPECTED_DATA_VERSION"));
      expect(res.results).toHaveLength(3);
      expect(res.results[0].post_id).toBe(expected<string>("CROSS_EXPECTED_TOP_POST_ID"));
      const indexed = new Set(expected<string[]>("CROSS_INDEXED_POST_IDS"));
      for (const post of res.results) expect(indexed.has(post.post_id)).toBe(true);
    } finally {
      delete process.env.BACKEND_URL;
    }
  });

  // Integration (cross-component) test: a real POST /draft response from the ML API parses with the frontend's
  // DraftResponse contract and cites the source and the indexed posts that were sent.
  // Why: the Draft studio renders this response directly; a renamed or missing field would break the page
  // even though the API's own tests still pass.
  it("parses a real draft response with the frontend contract", async () => {
    const source = { material_id: "m-cross", title: "Lab notes", text: "We ran 8 benchmarks; judges disagreed on 3." };
    const res = await fetch(new URL("/draft", ML_API), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ idea: expected<string>("CROSS_QUERY") + " in our lab", n: 2, context_k: 2, sources: [source] }),
    });
    expect(res.status).toBe(200);
    const body = DraftResponse.parse(await res.json());
    expect(body.drafts).toHaveLength(2);
    expect(body.evidence.sources).toEqual([{ material_id: "m-cross", title: "Lab notes", chars: source.text.length }]);
    const indexed = new Set(expected<string[]>("CROSS_INDEXED_POST_IDS"));
    for (const post of body.evidence.posts) expect(indexed.has(post.post_id)).toBe(true);
  });
});
