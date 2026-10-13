/**
 * Optimistic auth redirects only: checks that a session cookie exists, nothing more.
 * Real authorization happens in the Data Access Layer (src/lib/dal.ts) and in each Route Handler.
 */
import { getSessionCookie } from "better-auth/cookies";
import { NextResponse, type NextRequest } from "next/server";

const WORKSPACE_PREFIXES = ["/overview", "/library", "/ideas", "/published", "/experiments", "/account"];

export function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const hasSession = Boolean(getSessionCookie(request));
  const isWorkspace = WORKSPACE_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  if (isWorkspace && !hasSession) {
    const url = new URL("/signin", request.nextUrl);
    url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/overview/:path*", "/library/:path*", "/ideas/:path*", "/published/:path*", "/experiments/:path*", "/account/:path*"],
};
