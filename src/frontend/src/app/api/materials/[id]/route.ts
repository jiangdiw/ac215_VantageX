import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { MaterialError, deleteMaterial, updateMaterial } from "@/lib/materials";
import { MaterialUpdate } from "@/lib/materials-contract";
import { BackendError } from "@/lib/retrieval";

function failure(err: unknown) {
  if (err instanceof MaterialError) return NextResponse.json({ error: err.message }, { status: err.status });
  if (err instanceof BackendError) return NextResponse.json({ error: err.message }, { status: 502 });
  throw err;
}

async function writer() {
  const user = await readSession();
  if (!user) return { error: NextResponse.json({ error: "Sign in required" }, { status: 401 }) };
  if (user.isDemo) {
    return { error: NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 }) };
  }
  return { user };
}

/** PATCH /api/materials/:id  {permission} -> Material */
export async function PATCH(request: NextRequest, ctx: RouteContext<"/api/materials/[id]">) {
  const { user, error } = await writer();
  if (error) return error;
  const parsed = MaterialUpdate.safeParse(await request.json().catch(() => null));
  if (!parsed.success) return NextResponse.json({ error: "Expected {permission}" }, { status: 400 });
  try {
    const { id } = await ctx.params;
    return NextResponse.json(await updateMaterial(user.userId, id, parsed.data.permission));
  } catch (err) {
    return failure(err);
  }
}

/** DELETE /api/materials/:id -> 204 */
export async function DELETE(_request: NextRequest, ctx: RouteContext<"/api/materials/[id]">) {
  const { user, error } = await writer();
  if (error) return error;
  try {
    const { id } = await ctx.params;
    await deleteMaterial(user.userId, id);
    return new NextResponse(null, { status: 204 });
  } catch (err) {
    return failure(err);
  }
}
