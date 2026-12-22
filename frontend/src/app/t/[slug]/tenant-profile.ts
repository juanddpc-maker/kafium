import "server-only";

import { headers } from "next/headers";
import { notFound, permanentRedirect } from "next/navigation";
import { cache } from "react";

import { apiGet, type PublicTenantProfile } from "@/lib/api";
import { isValidTenantSlug } from "@/lib/tenant-slug";

export type TenantLookup =
  { kind: "ok"; profile: PublicTenantProfile } | { kind: "unavailable" } | { kind: "api-down" };

/** Resolve the tenant once per request (layout and pages share the result). */
export const loadTenant = cache(async (slug: string): Promise<TenantLookup> => {
  if (!isValidTenantSlug(slug)) notFound();
  const res = await apiGet<PublicTenantProfile>(
    `/api/v1/t/${encodeURIComponent(slug)}/public/profile`,
  );
  if (res.ok) return { kind: "ok", profile: res.data };
  if (res.movedTo && isValidTenantSlug(res.movedTo)) {
    // Old address: same page under the new one (the proxy passes the path along).
    const path = (await headers()).get("x-kafium-path") ?? `/t/${slug}`;
    const prefix = `/t/${slug}`;
    const rest = path.startsWith(prefix) ? path.slice(prefix.length) : "";
    permanentRedirect(`/t/${res.movedTo}${rest}`);
  }
  if (res.status === 404) notFound();
  if (res.status === 403) return { kind: "unavailable" };
  return { kind: "api-down" };
});
