/** Same rule as the database CHECK on kafium.tenants.slug. */
const SLUG = /^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$/;

export function isValidTenantSlug(value: string): boolean {
  return SLUG.test(value);
}

/**
 * Production host -> tenant slug ("casacafe.kafium.com" -> "casacafe").
 * Returns "control" for the platform host and null when the host is not a
 * tenant subdomain of `rootDomain` (local development uses /t/{slug} paths).
 */
export function slugFromHost(host: string, rootDomain: string | undefined): string | null {
  if (!rootDomain) return null;
  const hostname = host.split(":")[0]!.toLowerCase();
  const root = rootDomain.toLowerCase();
  if (!hostname.endsWith(`.${root}`)) return null;
  const sub = hostname.slice(0, -(root.length + 1));
  if (sub === "control") return "control";
  return isValidTenantSlug(sub) ? sub : null;
}
