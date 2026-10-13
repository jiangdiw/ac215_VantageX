/**
 * Optimistic auth redirects only (cookie check, no data access). Real authorization
 * happens in the Data Access Layer (src/lib/dal.ts) and in each Route Handler.
 */
import { NextResponse, type NextRequest } from "next/server";

import { decodeSession, SESSION_COOKIE } from "./lib/session-token";

const WORKSPACE_PREFIXES = ["/overview", "/library", "/ideas", "/published", "/experiments", "/account"];

export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  const session = await decodeSession(request.cookies.get(SESSION_COOKIE)?.value);
  const isWorkspace = WORKSPACE_PREFIXES.some((p) => pathname === p || pathname.startsWith(`${p}/`));

  if (isWorkspace && !session) {
    const url = new URL("/signin", request.nextUrl);
    url.searchParams.set("next", pathname + search);
    return NextResponse.redirect(url);
  }
  if (pathname === "/signin" && session) {
    return NextResponse.redirect(new URL("/overview", request.nextUrl));
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/overview/:path*", "/library/:path*", "/ideas/:path*", "/published/:path*", "/experiments/:path*", "/account/:path*", "/signin"],
};
