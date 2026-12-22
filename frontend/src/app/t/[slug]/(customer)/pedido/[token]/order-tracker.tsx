"use client";

import { Check, Clock, Loader2 } from "lucide-react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";

import { BranchLocation } from "@/components/maps/branch-location";
import { type BranchAddress } from "@/lib/branch-address";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";

type Tracked = {
  number: number;
  branch_name: string;
  branch_address: BranchAddress;
  branch_phone: string | null;
  customer_label: string | null;
  order_status: string;
  payment_status: string;
  fulfillment_status: string;
  currency: string;
  total_minor: number;
  items: {
    name: Record<string, string>;
    variant: Record<string, string> | null;
    quantity: number;
    line_total_minor: number;
    modifiers: { name: Record<string, string> }[];
  }[];
  placed_at: string;
  pickup_at: string | null;
};

const STEPS = ["PENDING", "PREPARING", "READY", "COMPLETED"] as const;
const POLL_MS = 10_000;

export function OrderTracker({ slug, token }: { slug: string; token: string }) {
  const t = useTranslations("menu.track");
  const locale = useLocale();
  const [order, setOrder] = useState<Tracked | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        const res = await fetch(
          `/api/v1/t/${slug}/public/orders/track/${encodeURIComponent(token)}`,
          { cache: "no-store" },
        );
        if (cancelled) return;
        if (res.status === 404) return setMissing(true);
        if (res.ok) setOrder((await res.json()) as Tracked);
      } catch {
        // keep the last state; try again on the next tick
      }
      if (!cancelled) timer = setTimeout(load, POLL_MS);
    }
    // Coming back to the page (phone unlocked, tab switched) refreshes at once.
    function onVisible() {
      if (document.visibilityState !== "visible" || cancelled) return;
      if (timer) clearTimeout(timer);
      void load();
    }
    void load();
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      cancelled = true;
      if (timer) clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [slug, token]);

  if (missing)
    return (
      <p role="alert" className="rounded-xl border border-border p-5 text-sm">
        {t("notFound")}
      </p>
    );
  if (!order)
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        {t("loading")}
      </p>
    );

  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const money = (m: number) => formatMoney(m, order.currency, locale);
  const time = (iso: string) =>
    new Intl.DateTimeFormat(locale, { timeStyle: "short" }).format(new Date(iso));
  const cancelled = order.order_status === "CANCELLED";
  const current = STEPS.indexOf(order.fulfillment_status as (typeof STEPS)[number]);

  return (
    <div className="flex flex-col gap-6" data-testid="order-tracker">
      <section className="rounded-2xl bg-tenant-primary px-6 py-8 text-center text-tenant-primary-foreground shadow-sm">
        <p className="text-sm uppercase tracking-widest opacity-80">{t("yourOrder")}</p>
        <p className="mt-1 text-5xl font-semibold tabular-nums" data-testid="track-number">
          #{order.number}
        </p>
        <p className="mt-2 opacity-90">
          {order.customer_label} · {order.branch_name}
        </p>
        <p className="mt-1 text-sm opacity-80">
          {order.pickup_at ? t("pickupAt", { time: time(order.pickup_at) }) : t("asap")}
        </p>
      </section>

      {cancelled ? (
        <p
          role="status"
          className="rounded-xl border border-destructive/40 bg-destructive/10 p-4 text-sm text-destructive"
          data-testid="track-status"
        >
          {t("cancelled")}
        </p>
      ) : (
        <ol className="grid grid-cols-4 gap-2" data-testid="track-steps" aria-live="polite">
          {STEPS.map((step, i) => {
            const done = i < current || order.fulfillment_status === "COMPLETED";
            const now = i === current && order.fulfillment_status !== "COMPLETED";
            return (
              <li
                key={step}
                aria-current={now ? "step" : undefined}
                className={cn(
                  "flex flex-col items-center gap-1 rounded-xl border p-3 text-center text-xs",
                  now
                    ? "border-tenant-accent bg-tenant-accent/10 font-semibold"
                    : done
                      ? "border-border text-foreground"
                      : "border-border text-muted-foreground",
                )}
              >
                {done ? (
                  <Check className="size-4 text-success" aria-hidden="true" />
                ) : (
                  <Clock className="size-4" aria-hidden="true" />
                )}
                {t(`steps.${step}`)}
              </li>
            );
          })}
        </ol>
      )}
      {!cancelled ? (
        <p className="text-center text-sm font-medium" data-testid="track-status">
          {t(`now.${order.fulfillment_status}`)}
        </p>
      ) : null}

      <section className="rounded-xl border border-border bg-background p-5 shadow-sm">
        <ul className="divide-y divide-border text-sm">
          {order.items.map((it, i) => (
            <li key={i} className="flex justify-between gap-3 py-2">
              <span>
                {it.quantity} × {text(it.name)}
                {it.variant ? ` · ${text(it.variant)}` : ""}
                {it.modifiers.length ? (
                  <span className="block text-xs text-muted-foreground">
                    {it.modifiers.map((m) => text(m.name)).join(", ")}
                  </span>
                ) : null}
              </span>
              <span className="tabular-nums">{money(it.line_total_minor)}</span>
            </li>
          ))}
        </ul>
        <div className="mt-3 flex items-center justify-between border-t border-border pt-3">
          <span className="font-semibold">{t("total")}</span>
          <span className="text-lg font-semibold tabular-nums" data-testid="track-total">
            {money(order.total_minor)}
          </span>
        </div>
        <p className="mt-1 text-xs text-muted-foreground" data-testid="track-payment">
          {order.payment_status === "PAID" ? t("paid") : t("payAtPickup")}
        </p>
      </section>
      {order.order_status !== "COMPLETED" && order.order_status !== "CANCELLED" ? (
        <section className="rounded-xl border border-border bg-background p-5 shadow-sm">
          <h2 className="mb-3 text-sm font-medium text-muted-foreground">{t("pickupWhere")}</h2>
          <BranchLocation
            name={order.branch_name}
            address={order.branch_address ?? {}}
            phone={order.branch_phone ?? null}
          />
        </section>
      ) : null}
      <p className="text-center text-xs text-muted-foreground">{t("keepLink")}</p>
      <Link
        href={`/t/${slug}/menu`}
        className="text-center text-sm underline-offset-4 hover:underline"
      >
        {t("backToMenu")}
      </Link>
    </div>
  );
}
