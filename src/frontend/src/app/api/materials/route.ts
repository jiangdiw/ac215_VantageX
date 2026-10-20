import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { MaterialError, addMaterial, listMaterials, sourcesAvailable } from "@/lib/materials";
import { MAX_UPLOAD_BYTES, Permission, isSupportedFile, type MaterialList } from "@/lib/materials-contract";
import { BackendError } from "@/lib/retrieval";

const READ_ONLY = "The demo workspace is shared and read-only. Sign in with your own account to add sources.";

function failure(err: unknown) {
  if (err instanceof MaterialError) return NextResponse.json({ error: err.message }, { status: err.status });
  if (err instanceof BackendError) return NextResponse.json({ error: err.message }, { status: 502 });
  throw err;
}

/** GET /api/materials -> MaterialList for the signed-in user. */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  try {
    const live = sourcesAvailable();
    const body: MaterialList = {
      mode: live ? "live" : "demo",
      read_only: !live || user.isDemo,
      materials: await listMaterials(user.userId),
    };
    return NextResponse.json(body);
  } catch (err) {
    return failure(err);
  }
}

/**
 * POST /api/materials (multipart): file (.pdf / .txt / .md) or note (text), plus title and permission.
 * The file is indexed into the user's personal index by the ML API; the original is not kept.
 */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: READ_ONLY }, { status: 403 });
  if (!sourcesAvailable()) {
    return NextResponse.json({ error: "Sources need the ML API; this deployment runs in demo mode" }, { status: 503 });
  }

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return NextResponse.json({ error: "Expected a multipart form" }, { status: 400 });
  }
  const permission = Permission.safeParse(form.get("permission") ?? "publishable");
  if (!permission.success) return NextResponse.json({ error: "Unknown permission" }, { status: 400 });
  const title = String(form.get("title") ?? "").trim().slice(0, 200);

  let file = form.get("file");
  const note = String(form.get("note") ?? "").trim();
  if (!(file instanceof File) && note) {
    if (!title) return NextResponse.json({ error: "Give the note a title" }, { status: 400 });
    file = new File([note], "note.md", { type: "text/markdown" });
  }
  if (!(file instanceof File)) return NextResponse.json({ error: "Choose a file or write a note" }, { status: 400 });
  if (file.size > MAX_UPLOAD_BYTES) return NextResponse.json({ error: "File larger than 20 MB" }, { status: 413 });
  if (!isSupportedFile(file.name)) {
    return NextResponse.json({ error: "Only PDF, .txt and .md files are supported for now" }, { status: 415 });
  }

  try {
    const material = await addMaterial(user.userId, file, title || file.name.replace(/\.[^.]+$/, ""), permission.data);
    return NextResponse.json(material, { status: 201 });
  } catch (err) {
    return failure(err);
  }
}
