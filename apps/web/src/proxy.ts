import { NextResponse, type NextRequest } from "next/server";

import { slugFromHost } from "@/lib/tenant-slug";

/**
 * Production: {slug}.kafium.com/x -> /t/{slug}/x and control.kafium.com/x ->
 * /control/x, so one route tree serves both. Locally KAFIUM_ROOT_DOMAIN is
 * unset and paths are used as-is (/t/casacafe/menu, /control).
 */
export function proxy(request: NextRequest) {
  const target = slugFromHost(request.headers.get("host") ?? "", process.env.KAFIUM_ROOT_DOMAIN);
  if (!target) return NextResponse.next();

  const url = request.nextUrl.clone();
  const prefix = target === "control" ? "/control" : `/t/${target}`;
  if (!url.pathname.startsWith(prefix)) {
    url.pathname = `${prefix}${url.pathname === "/" ? "" : url.pathname}`;
    return NextResponse.rewrite(url);
  }
  return NextResponse.next();
}

export const config = {
  matcher: ["/((?!api/|media/|_next/|favicon.ico).*)"],
};
