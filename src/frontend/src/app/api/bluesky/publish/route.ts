import { NextResponse, type NextRequest } from "next/server";

import { BlueskyError } from "@/lib/bluesky-api";
import { readSession } from "@/lib/dal";
import { PublishError, publishPost } from "@/lib/publish";

/** Largest request body we accept (Cloud Run's limit); per-file limits are checked in publishPost. */
export const MAX_REQUEST_BYTES = 32_000_000;

/**
 * POST /api/bluesky/publish (multipart form: text, confirm=yes, media[]*) -> the published post's address.
 * Publishes to the signed-in user's own Bluesky account. The confirm field must be "yes": the post is public.
 */
export async function POST(request: NextRequest) {
  const user = await readSession();
  if (!user) return NextResponse.json({ error: "Sign in required" }, { status: 401 });
  if (user.isDemo) return NextResponse.json({ error: "The demo workspace is read-only." }, { status: 403 });

  if (Number(request.headers.get("content-length") ?? 0) > MAX_REQUEST_BYTES) {
    return NextResponse.json({ error: "The attachments are too large. Images up to 1 MB each, one video up to 30 MB." }, { status: 413 });
  }
  let form: FormData;
  try {
    form = await request.formData();
  } catch {
    return NextResponse.json({ error: "Send the post as a form" }, { status: 400 });
  }
  if (form.get("confirm") !== "yes") {
    return NextResponse.json({ error: "Confirm before publishing. The post goes out publicly." }, { status: 400 });
  }

  const media = form.getAll("media").filter((v): v is File => v instanceof File);
  try {
    const result = await publishPost(user.userId, { text: String(form.get("text") ?? ""), media });
    return NextResponse.json(result);
  } catch (err) {
    if (err instanceof PublishError || err instanceof BlueskyError) {
      return NextResponse.json({ error: err.message }, { status: err.status });
    }
    throw err;
  }
}
