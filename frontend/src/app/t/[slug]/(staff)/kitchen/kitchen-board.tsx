"use client";

import { Clock } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { BranchPicker, useBranch, type BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

type KitchenOrder = {
  id: string;
  number: number;
  fulfillment_type: string;
  fulfillment_status: "PENDING" | "PREPARING" | "READY";
  customer_label: string | null;
  notes: string | null;
  items: {
    name: Record<string, string>;
    quantity: number;
    variant?: Record<string, string> | null;
    modifiers?: { group: Record<string, string>; name: Record<string, string> }[];
    note?: string | null;
  }[];
  placed_at: string;
  version: number;
  source?: string;
  payment_status?: string;
  pickup_at?: string | null;
};

const COLUMNS = ["PENDING", "PREPARING", "READY"] as const;
const NEXT = { PENDING: "PREPARING", PREPARING: "READY", READY: "COMPLETED" } as const;
const POLL_MS = 5000;

export function KitchenBoard({ slug, branches }: { slug: string; branches: BranchOption[] }) {
  const t = useTranslations("kitchen");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const allowed = me.permissions.includes("kitchen.access");
  const [branch, setBranch] = useBranch(slug, branches);
  const [orders, setOrders] = useState<KitchenOrder[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());

  const fetchOrders = useCallback(async (): Promise<KitchenOrder[] | null> => {
    if (!branch) return null;
    try {
      const res = await authFetch(
        apiPrefix,
        `/kitchen/orders?branch=${encodeURIComponent(branch)}`,
      );
      return res.ok ? ((await res.json()) as KitchenOrder[]) : null;
    } catch {
      return null;
    }
  }, [apiPrefix, branch]);

  // Polling for now; live updates (SSE) come with online ordering.
  useEffect(() => {
    if (!allowed) return;
    let cancelled = false;
    const tick = () =>
      fetchOrders().then((result) => {
        if (cancelled) return;
        if (result) setOrders(result);
        setFailed(!result);
        setNow(Date.now());
      });
    void tick();
    const timer = window.setInterval(tick, POLL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [fetchOrders, allowed]);

  async function advance(order: KitchenOrder) {
    setBusyId(order.id);
    setNotice(null);
    try {
      const res = await authFetch(apiPrefix, `/kitchen/orders/${order.id}/status`, {
        method: "POST",
        body: JSON.stringify({ to: NEXT[order.fulfillment_status], version: order.version }),
      });
      if (!res.ok) setNotice(res.status === 409 ? t("conflict") : t("error"));
    } catch {
      setNotice(t("error"));
    } finally {
      const fresh = await fetchOrders();
      if (fresh) setOrders(fresh);
      setBusyId(null);
    }
  }

  if (!allowed) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }

  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const minutes = (iso: string) => Math.max(0, Math.floor((now - Date.parse(iso)) / 60000));

  return (
    <div className="flex flex-col gap-4">
      <BranchPicker branches={branches} value={branch} onChange={setBranch} />
      {failed ? (
        <p role="status" className="text-sm text-warning">
          {t("loadError")}
        </p>
      ) : null}
      {notice ? (
        <p role="alert" className="text-sm text-destructive">
          {notice}
        </p>
      ) : null}
      <div className="grid gap-4 md:grid-cols-3">
        {COLUMNS.map((status) => {
          const list = (orders ?? []).filter((o) => o.fulfillment_status === status);
          return (
            <section
              key={status}
              aria-label={t(`columns.${status}`)}
              className="flex flex-col gap-3 rounded-2xl bg-muted/60 p-3"
              data-testid={`kitchen-${status}`}
            >
              <h2 className="flex items-center justify-between px-1 text-sm font-semibold">
                {t(`columns.${status}`)}
                <span className="rounded-full bg-background px-2 py-0.5 text-xs tabular-nums">
                  {list.length}
                </span>
              </h2>
              {list.length === 0 ? (
                <p className="px-1 pb-2 text-sm text-muted-foreground">{t("empty")}</p>
              ) : null}
              {list.map((o) => (
                <article
                  key={o.id}
                  className={cn(
                    "rounded-xl border bg-background p-4 shadow-sm",
                    status === "READY" ? "border-success/50" : "border-border",
                  )}
                  data-testid="kitchen-order"
                >
                  <header className="flex items-baseline justify-between gap-2">
                    <p className="text-xl font-semibold tabular-nums">#{o.number}</p>
                    <p className="flex items-center gap-1 text-xs text-muted-foreground">
                      <Clock className="size-3.5" aria-hidden="true" />
                      {t("minutes", { count: minutes(o.placed_at) })}
                    </p>
                  </header>
                  <p className="text-sm text-muted-foreground">
                    {[
                      o.customer_label,
                      o.fulfillment_type === "DINE_IN" ? t("dineIn") : t("takeaway"),
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </p>
                  <ul className="mt-2 space-y-0.5 text-sm">
                    {o.items.map((it, i) => (
                      <li key={i}>
                        <span className="font-semibold tabular-nums">{it.quantity}×</span>{" "}
                        {text(it.name)}
                        {it.variant ? (
                          <span
                            className="ml-1.5 rounded bg-muted px-1.5 py-0.5 text-xs font-semibold"
                            data-testid="kitchen-size"
                          >
                            {text(it.variant)}
                          </span>
                        ) : null}
                        {it.modifiers?.length ? (
                          <span
                            className="block pl-5 text-xs text-muted-foreground"
                            data-testid="kitchen-modifiers"
                          >
                            {it.modifiers.map((m) => text(m.name)).join(", ")}
                          </span>
                        ) : null}
                        {it.note ? (
                          <span
                            className="mt-0.5 block pl-5 text-xs font-semibold text-warning"
                            data-testid="kitchen-note"
                          >
                            {it.note}
                          </span>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                  {o.notes ? <p className="mt-2 text-sm italic">{o.notes}</p> : null}
                  {o.source === "ONLINE" ? (
                    <p
                      className="mt-2 flex flex-wrap gap-1.5 text-xs font-medium"
                      data-testid="kitchen-online"
                    >
                      <span className="rounded bg-tenant-accent/15 px-1.5 py-0.5 text-tenant-accent">
                        {t("online")}
                      </span>
                      {o.pickup_at ? (
                        <span className="rounded bg-muted px-1.5 py-0.5">
                          {t("pickupAt", {
                            time: new Intl.DateTimeFormat(locale, { timeStyle: "short" }).format(
                              new Date(o.pickup_at),
                            ),
                          })}
                        </span>
                      ) : null}
                      {o.payment_status === "UNPAID" ? (
                        <span className="rounded bg-warning/15 px-1.5 py-0.5 text-warning">
                          {t("unpaid")}
                        </span>
                      ) : null}
                    </p>
                  ) : null}
                  {status === "READY" && o.payment_status === "UNPAID" ? (
                    <p className="mt-3 text-center text-xs text-muted-foreground">
                      {t("chargeFirst")}
                    </p>
                  ) : (
                    <Button
                      className="mt-3 w-full"
                      variant={status === "READY" ? "outline" : "default"}
                      disabled={busyId === o.id}
                      onClick={() => void advance(o)}
                    >
                      {t(`actions.${status}`)}
                    </Button>
                  )}
                </article>
              ))}
            </section>
          );
        })}
      </div>
    </div>
  );
}
