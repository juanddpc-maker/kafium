import "server-only";

import type { BranchAddress } from "@/lib/branch-address";

/** Base URL for server-side calls from Next.js to the API. */
export function apiInternalUrl(): string {
  return (process.env.API_INTERNAL_URL ?? "http://localhost:8000").replace(/\/$/, "");
}

export type ApiResult<T> =
  | { ok: true; status: number; data: T }
  | { ok: false; status: number; code: string | null; movedTo?: string };

/** GET a JSON resource from the API. Network failures come back as status 0. */
export async function apiGet<T>(
  path: string,
  init?: { revalidate?: number },
): Promise<ApiResult<T>> {
  try {
    const res = await fetch(`${apiInternalUrl()}${path}`, {
      headers: { Accept: "application/json" },
      next: { revalidate: init?.revalidate ?? 0 },
      signal: AbortSignal.timeout(5000),
    });
    const body = (await res.json().catch(() => null)) as Record<string, unknown> | null;
    if (res.ok) return { ok: true, status: res.status, data: body as T };
    return {
      ok: false,
      status: res.status,
      code: typeof body?.code === "string" ? body.code : null,
      // An old cafeteria address answers with the new one (changed in Kafium Control).
      movedTo: res.headers.get("x-kafium-tenant-slug") ?? undefined,
    };
  } catch {
    return { ok: false, status: 0, code: "network.unreachable" };
  }
}

/** A cafeteria's public profile, following it if its address changed. */
export async function getTenantProfile(slug: string): Promise<ApiResult<PublicTenantProfile>> {
  const res = await apiGet<PublicTenantProfile>(
    `/api/v1/t/${encodeURIComponent(slug)}/public/profile`,
  );
  if (!res.ok && res.movedTo) {
    return apiGet<PublicTenantProfile>(
      `/api/v1/t/${encodeURIComponent(res.movedTo)}/public/profile`,
    );
  }
  return res;
}

export type PublicTenantProfile = {
  slug: string;
  commercial_name: string;
  branding: {
    color_primary: string;
    color_secondary: string;
    color_accent: string;
    color_background: string;
    tagline: Record<string, string>;
  };
  settings: {
    currency: string;
    default_locale: string;
    enabled_locales: string[];
    time_zone: string;
  };
  branches: {
    code: string;
    name: string;
    time_zone: string;
    address: BranchAddress;
    phone: string | null;
  }[];
};

export type PublicMenu = {
  currency: string;
  categories: {
    id: string;
    name: Record<string, string>;
    products: {
      id: string;
      name: Record<string, string>;
      description: Record<string, string>;
      price_minor: number;
      is_loyalty_eligible: boolean;
      variants?: { id: string; name: Record<string, string>; price_minor: number }[];
      modifier_groups?: {
        id: string;
        name: Record<string, string>;
        selection: "SINGLE" | "MULTIPLE";
        is_required: boolean;
        max_select: number;
        options: { id: string; name: Record<string, string>; price_delta_minor: number }[];
      }[];
    }[];
  }[];
};
