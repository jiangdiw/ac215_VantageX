import { toNextJsHandler } from "better-auth/next-js";

import { getAuth } from "@/lib/auth";

// All Better Auth endpoints: sign-up/in, Google OAuth callback, link-social, sessions, ...
export async function GET(request: Request) {
  return toNextJsHandler(await getAuth()).GET(request);
}

export async function POST(request: Request) {
  return toNextJsHandler(await getAuth()).POST(request);
}
