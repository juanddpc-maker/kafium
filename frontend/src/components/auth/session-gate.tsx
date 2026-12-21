"use client";

import { Loader2 } from "lucide-react";
import { usePathname, useRouter } from "next/navigation";
import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

import { fetchMe, type Me } from "@/lib/session";

type SessionValue = { me: Me; apiPrefix: string; loginHref: string };

const SessionContext = createContext<SessionValue | null>(null);

export function useSession(): SessionValue {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used inside <SessionGate>");
  return value;
}

/**
 * Shows the staff area only with a valid session; otherwise sends the person
 * to the login page. This is UX only: every API endpoint checks the session
 * and permissions itself.
 */
export function SessionGate({
  apiPrefix,
  loginHref,
  loadingLabel,
  children,
}: {
  apiPrefix: string;
  loginHref: string;
  loadingLabel: string;
  children: ReactNode;
}) {
  const router = useRouter();
  const pathname = usePathname();
  const [me, setMe] = useState<Me | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetchMe(apiPrefix).then((result) => {
      if (cancelled) return;
      if (result) setMe(result);
      else router.replace(`${loginHref}?next=${encodeURIComponent(pathname)}`);
    });
    return () => {
      cancelled = true;
    };
    // Re-check on every navigation inside the staff area.
  }, [apiPrefix, loginHref, pathname, router]);

  if (!me) {
    return (
      <div
        className="flex min-h-dvh items-center justify-center gap-2 text-sm text-muted-foreground"
        role="status"
        data-testid="session-loading"
      >
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        {loadingLabel}
      </div>
    );
  }
  return (
    <SessionContext.Provider value={{ me, apiPrefix, loginHref }}>
      {children}
    </SessionContext.Provider>
  );
}
