"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { authFetch } from "@/lib/session";

type Tenant = { slug: string; commercial_name: string; status: string; created_at: string };

export function TenantsTable({
  labels,
}: {
  labels: {
    name: string;
    slug: string;
    status: string;
    open: string;
    error: string;
    statuses: Record<string, string>;
  };
}) {
  const { apiPrefix } = useSession();
  const [rows, setRows] = useState<Tenant[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, "/tenants")
      .then(async (res) => {
        if (cancelled) return;
        if (res.ok) setRows((await res.json()) as Tenant[]);
        else setFailed(true);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [apiPrefix]);

  if (failed)
    return (
      <p role="alert" className="text-sm text-destructive">
        {labels.error}
      </p>
    );

  return (
    <div className="overflow-x-auto rounded-xl border border-border bg-background shadow-sm">
      <table className="w-full min-w-[480px] text-left text-sm" data-testid="tenants-table">
        <thead className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
          <tr>
            <th scope="col" className="px-5 py-3 font-semibold">
              {labels.name}
            </th>
            <th scope="col" className="px-5 py-3 font-semibold">
              {labels.slug}
            </th>
            <th scope="col" className="px-5 py-3 font-semibold">
              {labels.status}
            </th>
            <th scope="col" className="px-5 py-3">
              <span className="sr-only">{labels.open}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {(rows ?? []).map((t) => (
            <tr key={t.slug} className="border-b border-border last:border-0">
              <td className="px-5 py-3 font-medium">{t.commercial_name}</td>
              <td className="px-5 py-3 font-mono text-xs text-muted-foreground">{t.slug}</td>
              <td className="px-5 py-3">
                <span className="rounded-full bg-success/10 px-2.5 py-1 text-xs font-medium text-success">
                  {labels.statuses[t.status] ?? t.status}
                </span>
              </td>
              <td className="px-5 py-3 text-right">
                <Link
                  href={`/t/${t.slug}/menu`}
                  className="text-sm font-medium underline-offset-4 hover:underline"
                >
                  {labels.open}
                </Link>
              </td>
            </tr>
          ))}
          {rows === null ? (
            <tr>
              <td colSpan={4} className="px-5 py-6 text-center text-muted-foreground">
                …
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}
