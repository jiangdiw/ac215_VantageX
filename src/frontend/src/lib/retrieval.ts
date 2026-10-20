import "server-only";

import { anonymizeRetrieval } from "./anonymize";
import { RetrieveResponse, type RetrieveRequest } from "./retrieval-contract";
import { demoRetrieve } from "./retrieval-demo";

export class BackendError extends Error {}

/**
 * Live retrieval when BACKEND_URL points at the retrieval API; otherwise the bundled demo
 * data, so the app runs without the backend or any credentials. Authors are anonymized.
 */
export async function retrieve(req: RetrieveRequest): Promise<RetrieveResponse> {
  return anonymizeRetrieval(await retrieveRaw(req));
}

async function retrieveRaw(req: RetrieveRequest): Promise<RetrieveResponse> {
  const backend = process.env.BACKEND_URL;
  if (!backend) return demoRetrieve(req);

  let res: Response;
  try {
    res = await fetch(new URL("/retrieve", backend), {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(req),
      signal: AbortSignal.timeout(20_000),
      cache: "no-store",
    });
  } catch (err) {
    throw new BackendError(`Retrieval service unreachable: ${(err as Error).message}`);
  }
  if (!res.ok) throw new BackendError(`Retrieval service returned ${res.status}`);
  const parsed = RetrieveResponse.safeParse(await res.json());
  if (!parsed.success) throw new BackendError("Retrieval service returned an unexpected response");
  return parsed.data;
}
