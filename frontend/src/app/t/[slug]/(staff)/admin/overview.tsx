"use client";

import { MapPin, ShieldAlert, Users } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { formatMoney } from "@/lib/money";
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
  roles: Record<string, string>;
};

type SalesToday = {
  business_date: string;
  currency: string;
  orders: number;
  sales_minor: number;
  avg_ticket_minor: number;
  by_method: { method: "CASH" | "CARD"; orders: number; total_minor: number }[];
  club_members: number;
  recent: {
    id: string;
    number: number;
    branch_name: string;
    customer_label: string | null;
    fulfillment_status: string;
    total_minor: number;
    placed_at: string;
    items: {
      name: Record<string, string>;
      quantity: number;
      variant?: Record<string, string> | null;
      modifiers?: { group: Record<string, string>; name: Record<string, string> }[];
    }[];
  }[];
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

      <TodaySales stats={labels.stats} />
    </div>
  );
}

/** Today's real sales and Club members (needs orders.read). */
function TodaySales({ stats }: { stats: Record<string, string> }) {
  const t = useTranslations("sales");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const allowed = me.permissions.includes("orders.read");
  const [sales, setSales] = useState<SalesToday | null>(null);

  useEffect(() => {
    if (!allowed) return;
    let cancelled = false;
    authFetch(apiPrefix, "/sales/today")
      .then(async (res) => {
        if (!cancelled && res.ok) setSales((await res.json()) as SalesToday);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, allowed]);

  if (!allowed) return null;
  const money = (minor: number) => formatMoney(minor, sales?.currency ?? "MXN", locale);
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const time = (iso: string) =>
    new Intl.DateTimeFormat(locale, { hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
  const methods = sales?.by_method
    .map((m) =>
      t("byMethod", {
        method: t(`methods.${m.method}`),
        total: money(m.total_minor),
        count: m.orders,
      }),
    )
    .join(" · ");
  const real: Record<string, string | null> = {
    salesToday: sales ? money(sales.sales_minor) : null,
    orders: sales ? String(sales.orders) : null,
    avgTicket: sales ? money(sales.avg_ticket_minor) : null,
    clubMembers: sales ? String(sales.club_members) : null,
  };

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(stats).map(([key, label]) => (
          <div key={key} className="rounded-xl border border-border bg-background p-5 shadow-sm">
            <p className="text-sm text-muted-foreground">{label}</p>
            <p
              className="mt-2 text-3xl font-semibold tracking-tight tabular-nums"
              data-testid={`stat-${key}`}
            >
              {real[key] ?? "—"}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {key === "salesToday" && methods
                ? methods
                : sales && key !== "clubMembers"
                  ? t("today", { date: sales.business_date })
                  : ""}
            </p>
          </div>
        ))}
      </div>

      <section className="rounded-xl border border-border bg-background shadow-sm">
        <h2 className="border-b border-border px-5 py-3 text-base font-semibold">
          {t("recentTitle")}
        </h2>
        {!sales || sales.recent.length === 0 ? (
          <p className="px-5 py-6 text-sm text-muted-foreground">{t("noOrders")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="recent-orders">
              <thead className="text-left text-xs text-muted-foreground">
                <tr>
                  <th className="px-5 py-2 font-medium">{t("number")}</th>
                  <th className="px-3 py-2 font-medium">{t("time")}</th>
                  <th className="px-3 py-2 font-medium">{t("branch")}</th>
                  <th className="px-3 py-2 font-medium">{t("customer")}</th>
                  <th className="px-3 py-2 font-medium">{t("items")}</th>
                  <th className="px-3 py-2 font-medium">{t("status")}</th>
                  <th className="px-5 py-2 text-right font-medium">{t("total")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {sales.recent.map((o) => (
                  <tr key={o.id}>
                    <td className="px-5 py-2 font-semibold tabular-nums">{o.number}</td>
                    <td className="px-3 py-2 tabular-nums">{time(o.placed_at)}</td>
                    <td className="px-3 py-2">{o.branch_name}</td>
                    <td className="px-3 py-2">{o.customer_label ?? "—"}</td>
                    <td className="px-3 py-2">
                      {o.items
                        .map((i) => {
                          const extras = (i.modifiers ?? []).map((m) => text(m.name)).join(", ");
                          const size = i.variant ? ` ${text(i.variant)}` : "";
                          return `${i.quantity}× ${text(i.name)}${size}${extras ? ` (${extras})` : ""}`;
                        })
                        .join(", ")}
                    </td>
                    <td className="px-3 py-2">{t(`statuses.${o.fulfillment_status}`)}</td>
                    <td className="px-5 py-2 text-right font-medium tabular-nums">
                      {money(o.total_minor)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
