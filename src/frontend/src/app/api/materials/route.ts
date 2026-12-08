import { NextResponse, type NextRequest } from "next/server";

import { readSession } from "@/lib/dal";
import { cleanText, titleFromName } from "@/lib/material-text";
import { MaterialError, addMaterial, listMaterials } from "@/lib/materials";
import {
  MAX_SOURCE_CHARS,
  MAX_UPLOAD_BYTES,
  Permission,
  isSupportedFile,
  type MaterialList,
} from "@/lib/materials-contract";
import { PaperLinkError, downloadPaper } from "@/lib/paper-link";
import { pdfToText } from "@/lib/pdf-text";

const READ_ONLY = "The demo workspace is shared and read-only. Sign in with your own account to add sources.";

function failure(err: unknown) {
  if (err instanceof MaterialError || err instanceof PaperLinkError) {
    return NextResponse.json({ error: err.message }, { status: err.status });
  }
  throw err;
}

/** GET /api/materials -> MaterialList for the signed-in user. */
export async function GET() {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  const body: MaterialList = { read_only: user.isDemo, materials: await listMaterials(user.userId) };
  return NextResponse.json(body);
}

/**
 * POST /api/materials (multipart): exactly one of
 *   note  - text pasted by the user (needs a title),
 *   file  - a PDF (up to 20 MB),
 *   url   - an https link to a PDF; arXiv and OpenReview paper pages are turned into their PDF,
 * plus title (optional for files and links) and permission.
 * The text is stored in the database (a PDF's text is extracted here); the original file is not kept.
 */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: READ_ONLY }, { status: 403 });

  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return NextResponse.json({ error: "Expected a multipart form" }, { status: 400 });
  }
  const permission = Permission.safeParse(form.get("permission") ?? "publishable");
  if (!permission.success) return NextResponse.json({ error: "Unknown permission" }, { status: 400 });
  const title = String(form.get("title") ?? "").trim().slice(0, 200);

  const file = form.get("file");
  const note = String(form.get("note") ?? "").trim();
  const link = String(form.get("url") ?? "").trim();

  try {
    if (!(file instanceof File) && note) {
      if (!title) return NextResponse.json({ error: "Give the note a title" }, { status: 400 });
      const text = cleanText(note);
      if (text.length > MAX_SOURCE_CHARS) {
        return NextResponse.json(
          { error: `Notes can be up to ${MAX_SOURCE_CHARS.toLocaleString("en-US")} characters (this one has ${text.length.toLocaleString("en-US")}).` },
          { status: 413 },
        );
      }
      const material = await addMaterial(user.userId, { title, kind: "text", source: "note.md", permission: permission.data, text });
      return NextResponse.json(material, { status: 201 });
    }

    let bytes: Uint8Array;
    let fileName: string;
    let sourceUrl: string | null = null;
    if (file instanceof File) {
      if (file.size > MAX_UPLOAD_BYTES) return NextResponse.json({ error: "File larger than 20 MB" }, { status: 413 });
      if (!isSupportedFile(file.name)) return NextResponse.json({ error: "Only PDF files are supported." }, { status: 415 });
      bytes = new Uint8Array(await file.arrayBuffer());
      fileName = file.name;
    } else if (link) {
      const paper = await downloadPaper(link);
      bytes = new Uint8Array(paper.bytes);
      fileName = paper.fileName;
      sourceUrl = link.slice(0, 2000);
    } else {
      return NextResponse.json({ error: "Choose a PDF, paste a link or write a note" }, { status: 400 });
    }

    const { text, pages } = await pdfToText(bytes);
    const material = await addMaterial(user.userId, {
      title: title || titleFromName(fileName),
      kind: "pdf",
      source: fileName,
      sourceUrl,
      permission: permission.data,
      text,
      pages,
    });
    return NextResponse.json(material, { status: 201 });
  } catch (err) {
    return failure(err);
  }
}
