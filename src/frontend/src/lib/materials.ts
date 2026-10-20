import "server-only";

import { z } from "zod";

import { Material, type Permission } from "./materials-contract";
import { BackendError } from "./retrieval";

/** A 4xx answer from the backend whose message is safe to show (bad file, not found, ...). */
export class MaterialError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

function backend(): string | null {
  return process.env.BACKEND_URL || null;
}

async function call(path: string, init: RequestInit & { timeoutMs?: number } = {}): Promise<Response> {
  const base = backend();
  if (!base) throw new BackendError("Sources need the ML API; this deployment runs in demo mode");
  let res: Response;
  try {
    res = await fetch(new URL(path, base), {
      ...init,
      signal: AbortSignal.timeout(init.timeoutMs ?? 20_000),
      cache: "no-store",
    });
  } catch (err) {
    throw new BackendError(`Source service unreachable: ${(err as Error).message}`);
  }
  if (res.status >= 400 && res.status < 500) {
    const body = await res.json().catch(() => ({}));
    throw new MaterialError(res.status, typeof body.detail === "string" ? body.detail : `Request failed (${res.status})`);
  }
  if (!res.ok) throw new BackendError(`Source service returned ${res.status}`);
  return res;
}

export function sourcesAvailable(): boolean {
  return backend() !== null;
}

export async function listMaterials(userId: string): Promise<Material[]> {
  if (!backend()) return [];
  const res = await call(`/materials?${new URLSearchParams({ user_id: userId })}`);
  const parsed = z.array(Material).safeParse(await res.json());
  if (!parsed.success) throw new BackendError("Source service returned an unexpected response");
  return parsed.data;
}

export async function addMaterial(userId: string, file: File, title: string, permission: Permission): Promise<Material> {
  const form = new FormData();
  form.set("file", file, file.name);
  form.set("user_id", userId);
  form.set("title", title);
  form.set("permission", permission);
  // Large PDFs are embedded on CPU: allow time.
  const res = await call("/materials", { method: "POST", body: form, timeoutMs: 180_000 });
  return Material.parse(await res.json());
}

export async function updateMaterial(userId: string, id: string, permission: Permission): Promise<Material> {
  const res = await call(`/materials/${encodeURIComponent(id)}`, {
    method: "PATCH",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ user_id: userId, permission }),
  });
  return Material.parse(await res.json());
}

export async function deleteMaterial(userId: string, id: string): Promise<void> {
  await call(`/materials/${encodeURIComponent(id)}?${new URLSearchParams({ user_id: userId })}`, { method: "DELETE" });
}
