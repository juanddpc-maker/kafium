"use client";

import { Globe, Loader2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

type OnlineOrder = {
  id: string;
  number: number;
  customer_label: string | null;
  fulfillment_status: string;
  currency: string;
  total_minor: number;
  placed_at: string;
  pickup_at: string | null;
  version: number;
  items: { name: Record<string, string>; quantity: number }[];
};

const POLL_MS = 15_000;

/**
 * Orders customers placed from the menu link, waiting to be charged at pickup.
 * Charging is a money write: one Idempotency-Key per attempt.
 */
export function OnlineQueue({ branch }: { branch: string }) {
  const t = useTranslations("pos.online");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [orders, setOrders] = useState<OnlineOrder[]>([]);
  const [open, setOpen] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await authFetch(
        apiPrefix,
        `/pos/online-orders?branch=${encodeURIComponent(branch)}`,
      );
      return res.ok ? ((await res.json()) as OnlineOrder[]) : null;
    } catch {
      return null;
    }
  }, [apiPrefix, branch]);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function tick() {
      const list = await load();
      if (cancelled) return;
      if (list) setOrders(list);
      timer = setTimeout(tick, POLL_MS);
    }
    void tick();
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
    };
  }, [load]);

  if (orders.length === 0) return null;
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const time = (iso: string) =>
    new Intl.DateTimeFormat(locale, { timeStyle: "short" }).format(new Date(iso));

  return (
    <section
      className="rounded-xl border border-tenant-accent/40 bg-tenant-accent/5 p-4"
      aria-label={t("title", { count: orders.length })}
      data-testid="pos-online"
    >
      <h2 className="mb-3 flex items-center gap-2 text-sm font-semibold">
        <Globe className="size-4 text-tenant-accent" aria-hidden="true" />
        {t("title", { count: orders.length })}
      </h2>
      <ul className="flex flex-col gap-2">
        {orders.map((o) => {
          const money = (m: number) => formatMoney(m, o.currency, locale);
          return (
            <li
              key={o.id}
              className="rounded-lg border border-border bg-background p-3"
              data-testid="pos-online-order"
            >
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="text-lg font-semibold tabular-nums">#{o.number}</span>
                <span className="font-medium">{o.customer_label}</span>
                <span
                  className={cn(
                    "rounded-full px-2 py-0.5 text-xs",
                    o.fulfillment_status === "READY"
                      ? "bg-success/15 text-success"
                      : "bg-muted text-muted-foreground",
                  )}
                >
                  {t(`status.${o.fulfillment_status}`)}
                </span>
                <span className="text-xs text-muted-foreground">
                  {o.pickup_at ? t("pickupAt", { time: time(o.pickup_at) }) : t("asap")}
                </span>
                <span className="ml-auto font-semibold tabular-nums">{money(o.total_minor)}</span>
                {open !== o.id ? (
                  <Button size="sm" onClick={() => setOpen(o.id)} data-testid="pos-online-charge">
                    {t("charge")}
                  </Button>
                ) : null}
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {o.items.map((i) => `${i.quantity} × ${text(i.name)}`).join(", ")}
              </p>
              {open === o.id ? (
                <ChargeForm
                  order={o}
                  money={money}
                  onClose={() => setOpen(null)}
                  onDone={async () => {
                    setOpen(null);
                    const list = await load();
                    if (list) setOrders(list);
                  }}
                />
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function ChargeForm({
  order,
  money,
  onClose,
  onDone,
}: {
  order: OnlineOrder;
  money: (m: number) => string;
  onClose: () => void;
  onDone: () => Promise<void>;
}) {
  const t = useTranslations("pos.online");
  const { apiPrefix } = useSession();
  const [method, setMethod] = useState<"CASH" | "CARD">("CASH");
  const [received, setReceived] = useState("");
  const [attemptKey, setAttemptKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [change, setChange] = useState<number | null>(null);
  const receivedMinor = received.trim() ? parseToMinor(received) : order.total_minor;
  const preview =
    method === "CASH" && receivedMinor !== null && receivedMinor >= order.total_minor
      ? receivedMinor - order.total_minor
      : null;

  async function post(path: string, body: unknown, key?: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(apiPrefix, path, {
        method: "POST",
        headers: key ? { "Idempotency-Key": key } : {},
        body: JSON.stringify(body),
      });
      if (res.ok) return (await res.json()) as { payment: { change_minor: number } | null };
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      setError(
        code === "orders.cash_insufficient"
          ? t("errors.cash")
          : code === "orders.version_conflict" || code === "orders.already_paid"
            ? t("errors.changed")
            : t("errors.generic"),
      );
      setAttemptKey(null);
      return null;
    } catch {
      setError(t("errors.generic")); // keep the key: retrying is safe
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function charge() {
    if (method === "CASH" && receivedMinor === null) return setError(t("errors.cash"));
    const key = attemptKey ?? newUuid();
    setAttemptKey(key);
    const paid = await post(
      `/pos/orders/${order.id}/charge`,
      {
        version: order.version,
        payment:
          method === "CASH"
            ? { method, tendered_minor: receivedMinor ?? order.total_minor }
            : { method },
      },
      key,
    );
    if (paid) setChange(paid.payment?.change_minor ?? 0);
  }

  async function cancel() {
    const r = await post(`/pos/orders/${order.id}/cancel`, { version: order.version });
    if (r) await onDone();
  }

  if (change !== null)
    return (
      <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg bg-success/10 p-3 text-sm">
        <span className="font-medium text-success" data-testid="pos-online-paid">
          {method === "CASH" ? t("paidChange", { change: money(change) }) : t("paid")}
        </span>
        <Button size="sm" variant="outline" className="ml-auto" onClick={() => void onDone()}>
          {t("done")}
        </Button>
      </div>
    );

  return (
    <div className="mt-3 flex flex-col gap-3 rounded-lg bg-muted/50 p-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg bg-muted p-1" role="radiogroup" aria-label={t("method")}>
          {(["CASH", "CARD"] as const).map((m) => (
            <button
              key={m}
              type="button"
              role="radio"
              aria-checked={method === m}
              onClick={() => setMethod(m)}
              className={cn(
                "rounded-md px-3 py-1",
                method === m ? "bg-background font-medium shadow-sm" : "text-muted-foreground",
              )}
            >
              {t(`methods.${m}`)}
            </button>
          ))}
        </div>
        {method === "CASH" ? (
          <input
            className="h-9 w-32 rounded-md border border-border bg-background px-3"
            inputMode="decimal"
            placeholder={money(order.total_minor)}
            aria-label={t("received")}
            value={received}
            onChange={(e) => setReceived(e.target.value)}
            data-testid="pos-online-received"
          />
        ) : null}
        {preview !== null && preview > 0 ? (
          <span className="text-muted-foreground">{t("change", { change: money(preview) })}</span>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          disabled={busy}
          onClick={() => void charge()}
          data-testid="pos-online-confirm"
        >
          {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
          {t("chargeTotal", { total: money(order.total_minor) })}
        </Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={onClose}>
          {t("back")}
        </Button>
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto text-destructive"
          disabled={busy}
          onClick={() => void cancel()}
          data-testid="pos-online-cancel"
        >
          {t("cancel")}
        </Button>
      </div>
    </div>
  );
}
