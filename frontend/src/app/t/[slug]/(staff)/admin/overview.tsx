"use client";

import { MapPin, ShieldAlert, Users } from "lucide-react";
import { useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { StatCard } from "@/components/empty-state";
import { authFetch } from "@/lib/session";

type Overview = {
  commercial_name: string;
  branches: { code: string; name: string; time_zone: string }[];
  staff_count: number;
};

type Labels = {
  welcome: string;
  branches: string;
  staff: string;
  role: string;
  forbidden: string;
  error: string;
  stats: Record<string, string>;
  /** Per stat: what is pending and in which delivery real data arrives. */
  hints: Record<string, string>;
  roles: Record<string, string>;
};

type State = { kind: "loading" } | { kind: "ok"; data: Overview } | { kind: "forbidden" | "error" };

export function AdminOverview({ labels }: { labels: Labels }) {
  const { me, apiPrefix } = useSession();
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, "/admin/overview")
      .then(async (res) => {
        if (cancelled) return;
        if (res.ok) setState({ kind: "ok", data: (await res.json()) as Overview });
        else setState({ kind: res.status === 403 ? "forbidden" : "error" });
      })
      .catch(() => !cancelled && setState({ kind: "error" }));
    return () => {
      cancelled = true;
    };
  }, [apiPrefix]);

  const name = me.user.display_name ?? me.user.username;
  const roleNames = me.roles.map((r) => labels.roles[r] ?? r).join(", ");

  return (
    <div className="flex flex-col gap-6">
      <div className="rounded-xl border border-border bg-background p-5 shadow-sm">
        <p className="text-lg font-semibold" data-testid="welcome">
          {labels.welcome.replace("{name}", name)}
        </p>
        <p className="mt-1 text-sm text-muted-foreground">
          {labels.role}: {roleNames || "—"}
        </p>
      </div>

      {state.kind === "forbidden" ? (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm"
          data-testid="admin-forbidden"
        >
          <ShieldAlert className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
          <p>{labels.forbidden}</p>
        </div>
      ) : null}
      {state.kind === "error" ? (
        <p role="alert" className="text-sm text-destructive">
          {labels.error}
        </p>
      ) : null}

      {state.kind === "ok" ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-border bg-background p-5 shadow-sm">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <MapPin className="size-4" aria-hidden="true" />
              {labels.branches}
            </div>
            <p className="mt-2 text-3xl font-semibold tracking-tight">
              {state.data.branches.length}
            </p>
            <ul className="mt-3 flex flex-wrap gap-2" data-testid="admin-branches">
              {state.data.branches.map((b) => (
                <li key={b.code} className="rounded-full bg-muted px-3 py-1 text-xs font-medium">
                  {b.name}
                </li>
              ))}
            </ul>
          </div>
          <div className="rounded-xl border border-border bg-background p-5 shadow-sm">
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Users className="size-4" aria-hidden="true" />
              {labels.staff}
            </div>
            <p className="mt-2 text-3xl font-semibold tracking-tight" data-testid="staff-count">
              {state.data.staff_count}
            </p>
          </div>
        </div>
      ) : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(labels.stats).map(([key, label]) => (
          <StatCard key={key} label={label} hint={labels.hints[key] ?? ""} />
        ))}
      </div>
    </div>
  );
}
