/**
 * Browser-side session helpers for Kafium Identity.
 *
 * Tokens live in HttpOnly cookies set by the API (path-scoped per cafeteria),
 * never in localStorage. This module only reads the non-HttpOnly CSRF cookie
 * and echoes it in X-CSRF-Token on state-changing requests.
 */

export type Me = {
  user: { id: string; username: string; display_name: string | null; kind: string };
  roles: string[];
  permissions: string[];
};

export type LoginResult = { ok: true; me: Me } | { ok: false; code: string };

export const CONTROL_API = "/api/v1/control";
export const tenantApi = (slug: string) => `/api/v1/t/${slug}`;

export function readCookie(name: string, cookieString: string): string | null {
  for (const part of cookieString.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

function csrfHeader(): Record<string, string> {
  if (typeof document === "undefined") return {};
  const token = readCookie("kf_csrf", document.cookie);
  return token ? { "X-CSRF-Token": token } : {};
}

async function codeOf(res: Response): Promise<string> {
  const body = (await res.json().catch(() => null)) as { code?: unknown } | null;
  return typeof body?.code === "string" ? body.code : `http.${res.status}`;
}

// One refresh at a time per API prefix: parallel 401s share it, so a rotated
// refresh token is never replayed (which would end the session).
const inFlight = new Map<string, Promise<boolean>>();

function refresh(prefix: string): Promise<boolean> {
  let pending = inFlight.get(prefix);
  if (!pending) {
    pending = fetch(`${prefix}/auth/refresh`, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", ...csrfHeader() },
    })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => inFlight.delete(prefix));
    inFlight.set(prefix, pending);
  }
  return pending;
}

/** fetch() against the API with cookies, CSRF and one transparent refresh on 401. */
export async function authFetch(prefix: string, path: string, init: RequestInit = {}) {
  const method = (init.method ?? "GET").toUpperCase();
  const run = () =>
    fetch(`${prefix}${path}`, {
      ...init,
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(method === "GET" ? {} : csrfHeader()),
        ...(init.headers as Record<string, string> | undefined),
      },
    });
  let res = await run();
  if (res.status === 401 && (await refresh(prefix))) res = await run();
  return res;
}

export async function fetchMe(prefix: string): Promise<Me | null> {
  try {
    const res = await authFetch(prefix, "/auth/me");
    return res.ok ? ((await res.json()) as Me) : null;
  } catch {
    return null;
  }
}

export async function login(prefix: string, username: string, password: string) {
  try {
    const res = await fetch(`${prefix}/auth/login`, {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify({ username, password }),
    });
    if (res.ok) return { ok: true, me: (await res.json()) as Me } satisfies LoginResult;
    return { ok: false, code: await codeOf(res) } satisfies LoginResult;
  } catch {
    return { ok: false, code: "network.unreachable" } satisfies LoginResult;
  }
}

export async function logout(prefix: string): Promise<void> {
  await authFetch(prefix, "/auth/logout", { method: "POST" }).catch(() => undefined);
}

/**
 * Only same-area relative paths are accepted after login (no open redirect):
 * "/t/casacafe/pos" for Casa Café, "/control/..." for Control.
 */
export function safeNext(next: string | null | undefined, area: string, fallback: string) {
  if (!next || (!next.startsWith(`${area}/`) && next !== area)) return fallback;
  if (next.startsWith("//") || next.includes("\\") || next.includes("://")) return fallback;
  return next;
}
