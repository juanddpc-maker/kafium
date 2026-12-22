import { NextResponse, type NextRequest } from "next/server";

import { slugFromHost } from "@/lib/tenant-slug";

/**
 * Production: {slug}.kafium.com/x -> /t/{slug}/x and control.kafium.com/x ->
 * /control/x, so one route tree serves both. Locally KAFIUM_ROOT_DOMAIN is
 * unset and paths are used as-is (/t/casacafe/menu, /control).
 */
export function proxy(request: NextRequest) {
  // The tenant layout needs the path to send an old cafeteria address to the
  // same page under its new address.
  const forwarded = new Headers(request.headers);
  forwarded.set("x-kafium-path", request.nextUrl.pathname + request.nextUrl.search);
  const target = slugFromHost(request.headers.get("host") ?? "", process.env.KAFIUM_ROOT_DOMAIN);
  if (!target) return NextResponse.next({ request: { headers: forwarded } });

  const url = request.nextUrl.clone();
  const prefix = target === "control" ? "/control" : `/t/${target}`;
  if (!url.pathname.startsWith(prefix)) {
    url.pathname = `${prefix}${url.pathname === "/" ? "" : url.pathname}`;
    return NextResponse.rewrite(url, { request: { headers: forwarded } });
  }
  return NextResponse.next({ request: { headers: forwarded } });
}

export const config = {
  matcher: ["/((?!api/|media/|_next/|favicon.ico).*)"],
};
