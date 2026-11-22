import "server-only";

import { anonymizeDrafts } from "./anonymize";
import { DraftResponse, type DraftRequest } from "./drafts-contract";
import { fitSources } from "./material-text";
import { publishableTexts } from "./materials";
import { RetrieveRequest } from "./retrieval-contract";
import { demoRetrieve } from "./retrieval-demo";
import { BackendError } from "./retrieval";

/**
 * Live drafts from the Python backend when BACKEND_URL is set (it holds the Claude API key);
 * otherwise cached demo drafts, so the app and staff can run without any API keys.
 * Evidence authors are anonymized.
 */
export async function generateDrafts(req: DraftRequest, userId: string): Promise<DraftResponse> {
  return anonymizeDrafts(await generateDraftsRaw(req, userId));
}

async function generateDraftsRaw(req: DraftRequest, userId: string): Promise<DraftResponse> {
  const backend = process.env.BACKEND_URL;
  if (!backend) return demoDrafts(req);

  // The user's publishable sources, whole, read from our own database (owner-scoped; internal sources
  // never leave it). They are sent as text, so the ML API keeps no per-user data.
  const { sources, cut } = fitSources(await publishableTexts(userId, req.material_ids));

  let res: Response;
  try {
    res = await fetch(new URL("/draft", backend), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ idea: req.idea, n: req.n, context_k: req.context_k, sources }),
      signal: AbortSignal.timeout(120_000),
      cache: "no-store",
    });
  } catch (err) {
    throw new BackendError(`Draft service unreachable: ${(err as Error).message}`);
  }
  if (!res.ok) throw new BackendError(`Draft service returned ${res.status}`);
  const parsed = DraftResponse.safeParse(await res.json());
  if (!parsed.success) throw new BackendError("Draft service returned an unexpected response");
  return { ...parsed.data, sources_cut: cut };
}

const DEMO_ANGLES = [
  { lead: "We measured", rationale: "Leads with a concrete result; similar posts with numbers did well." },
  { lead: "Hot take:", rationale: "A clear opinion invites replies; keep the claim specific and sourced." },
  { lead: "Three things I learned about", rationale: "A short list is easy to scan; threads like this travel in this niche." },
];

/** Deterministic placeholder drafts built from the idea and the demo retrieval results. */
export function demoDrafts(req: DraftRequest): DraftResponse {
  const evidence = demoRetrieve(RetrieveRequest.parse({ query: req.idea, k: Math.max(req.context_k, 1) }));
  const ids = evidence.results.map((r) => r.post_id);
  const idea = req.idea.trim().replace(/\s+/g, " ");
  const drafts = Array.from({ length: req.n }, (_, i) => {
    const angle = DEMO_ANGLES[i % DEMO_ANGLES.length];
    return {
      id: `demo-${i + 1}`,
      text: `${angle.lead} ${idea.charAt(0).toLowerCase()}${idea.slice(1)}`.slice(0, 280),
      rationale: angle.rationale,
      evidence_post_ids: ids.slice(0, req.context_k),
      evidence_source_ids: [],
      score: null,
    };
  });
  return {
    mode: "demo",
    model: null,
    data_version: evidence.data_version,
    drafts,
    evidence: { posts: evidence.results.slice(0, req.context_k), sources: [] },
    sources_cut: [],
  };
}
