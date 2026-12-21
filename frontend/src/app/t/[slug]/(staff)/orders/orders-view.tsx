"use client";

import { ChevronLeft, Loader2, Search, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState, type ReactNode } from "react";

import { useSession } from "@/components/auth/session-gate";
import type { BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { formatMoney } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

type Text = Record<string, string>;
type Row = {
  id: string;
  number: number;
  branch_code: string;
  branch_name: string;
  business_date: string;
  placed_at: string;
  fulfillment_status: string;
  order_status: string;
  customer_name: string | null;
  customer_code: string | null;
  customer_label: string | null;
  items: number;
  total_minor: number;
  method: "CASH" | "CARD" | null;
  tendered_minor: number | null;
  change_minor: number;
  cashier: string | null;
};
type OrderList = {
  date_from: string;
  date_to: string;
  today: string;
  today_only: boolean;
  currency: string;
  count: number;
  total_minor: number;
  orders: Row[];
  has_more: boolean;
};
type Detail = {
  order_status: string;
  cashier: string | null;
  timeline: {
    machine: string;
    from_status: string | null;
    to_status: string;
    at: string;
    by: string | null;
  }[];
  order: {
    id: string;
    number: number;
    branch_name: string;
    business_date: string;
    fulfillment_type: string;
    fulfillment_status: string;
    customer_label: string | null;
    notes: string | null;
    currency: string;
    subtotal_minor: number;
    discount_minor: number;
    tax_minor: number;
    total_minor: number;
    customer: {
      id: string;
      display_name: string;
      customer_code: string;
      balance_stamps: number;
    } | null;
    stamps_earned: number;
    reward_redeemed: boolean;
    items: {
      name: Text;
      variant: Text | null;
      quantity: number;
      unit_price_minor: number;
      line_total_minor: number;
      modifiers: { group: Text; name: Text; price_delta_minor: number }[];
      note: string | null;
    }[];
    payment: {
      method: "CASH" | "CARD";
      amount_minor: number;
      tendered_minor: number | null;
      change_minor: number;
    } | null;
    placed_at: string;
  };
};

type Range = "today" | "yesterday" | "7d" | "30d" | "custom";
type Status = "" | "open" | "completed" | "cancelled";
type Method = "" | "CASH" | "CARD";

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function rangeDates(range: Range): { from: string; to: string } {
  const today = new Date();
  const from = new Date(today);
  const to = new Date(today);
  if (range === "yesterday") {
    from.setDate(today.getDate() - 1);
    to.setDate(today.getDate() - 1);
  }
  if (range === "7d") from.setDate(today.getDate() - 6);
  if (range === "30d") from.setDate(today.getDate() - 29);
  return { from: isoDate(from), to: isoDate(to) };
}

/** The order's state for people: cancelled wins, then the kitchen step. */
function statusOf(order_status: string, fulfillment_status: string): string {
  return order_status === "CANCELLED" ? "CANCELLED" : fulfillment_status;
}

const STATUS_STYLE: Record<string, string> = {
  PENDING: "bg-warning/15 text-foreground",
  PREPARING: "bg-warning/15 text-foreground",
  READY: "bg-tenant-accent/15 text-foreground",
  COMPLETED: "bg-success/15 text-foreground",
  CANCELLED: "bg-destructive/15 text-destructive",
};

/** Pedidos: find an order already placed and see what was sold, paid and given back. */
export function OrdersView({ branches }: { branches: BranchOption[] }) {
  const t = useTranslations("orders");
  const locale = useLocale();
  const { apiPrefix, me } = useSession();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const canAll = me.permissions.includes("orders.read");
  const canSee = canAll || me.permissions.includes("pos.access");

  const customer = params.get("customer") ?? "";
  // A customer link or a search looks across a wider window than "today".
  const [range, setRange] = useState<Range>(() =>
    canAll && (customer || params.get("q")) ? "30d" : "today",
  );
  const [custom, setCustom] = useState(() => rangeDates("7d"));
  const [branch, setBranch] = useState("");
  const [status, setStatus] = useState<Status>("");
  const [method, setMethod] = useState<Method>("");
  const [draft, setDraft] = useState(() => params.get("q") ?? "");
  const [q, setQ] = useState(() => params.get("q") ?? "");
  const selected = params.get("id") ?? "";
  const [page, setPage] = useState(1);
  const [result, setResult] = useState<{ key: string; list: OrderList | null; failed: boolean }>({
    key: "",
    list: null,
    failed: false,
  });

  const { from, to } = range === "custom" ? custom : rangeDates(range);
  const query = new URLSearchParams({ from, to, page: String(page) });
  if (branch) query.set("branch", branch);
  if (status) query.set("status", status);
  if (method) query.set("method", method);
  if (q.trim()) query.set("q", q.trim());
  if (customer) query.set("customer", customer);
  const key = query.toString();
  const list = result.list;
  const failed = result.failed && result.key === key;
  const loading = result.key !== key;

  useEffect(() => {
    if (!canSee) return;
    let cancelled = false;
    authFetch(apiPrefix, `/orders?${key}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) return setResult((r) => ({ ...r, key, failed: true }));
        const data = (await res.json()) as OrderList;
        if (!cancelled) setResult({ key, list: data, failed: false });
      })
      .catch(() => {
        if (!cancelled) setResult((r) => ({ ...r, key, failed: true }));
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, canSee, key]);

  function go(next: { id?: string; customer?: string }) {
    const query = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) query.set(k, v);
      else query.delete(k);
    }
    const s = query.toString();
    router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false });
  }

  if (!canSee) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }

  const money = (minor: number) => formatMoney(minor, list?.currency ?? "MXN", locale);
  const time = (iso: string) =>
    new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit" }).format(new Date(iso));
  const day = (iso: string) =>
    new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(
      new Date(`${iso}T12:00:00`),
    );
  const multiDay = list ? list.date_from !== list.date_to : false;
  // Each branch numbers its own orders, so say which branch when showing all.
  const showBranch = !branch && branches.length > 1;

  return (
    <div className={cn("grid gap-6", selected && "xl:grid-cols-[minmax(0,1fr)_420px]")}>
      <div className="flex min-w-0 flex-col gap-4">
        <form
          className="flex flex-col gap-3 rounded-xl border border-border bg-background p-4 shadow-sm"
          onSubmit={(e) => {
            e.preventDefault();
            setPage(1);
            setQ(draft);
          }}
          data-testid="orders-filters"
        >
          <div className="flex gap-2">
            <label className="relative flex-1">
              <span className="sr-only">{t("search")}</span>
              <Search
                className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground"
                aria-hidden="true"
              />
              <input
                type="search"
                value={draft}
                onChange={(e) => {
                  setDraft(e.target.value);
                  if (!e.target.value) {
                    setPage(1);
                    setQ("");
                  }
                }}
                placeholder={t("searchPlaceholder")}
                className="h-10 w-full rounded-md border border-border bg-background pr-3 pl-9 text-sm"
                data-testid="orders-search"
              />
            </label>
            <Button type="submit">{t("find")}</Button>
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            {canAll ? (
              <Chips
                label={t("when")}
                value={range}
                onChange={(v) => {
                  setPage(1);
                  setRange(v as Range);
                }}
                options={(["today", "yesterday", "7d", "30d", "custom"] as const).map((r) => ({
                  value: r,
                  label: t(`range.${r}`),
                }))}
                testid="orders-range"
              />
            ) : (
              <p className="text-muted-foreground" data-testid="orders-today-only">
                {t("todayOnly")}
              </p>
            )}
            {canAll && range === "custom" ? (
              <span className="flex items-center gap-2">
                <input
                  type="date"
                  aria-label={t("from")}
                  value={custom.from}
                  max={custom.to}
                  onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })}
                  className="h-9 rounded-md border border-border bg-background px-2"
                />
                –
                <input
                  type="date"
                  aria-label={t("to")}
                  value={custom.to}
                  min={custom.from}
                  onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })}
                  className="h-9 rounded-md border border-border bg-background px-2"
                />
              </span>
            ) : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
            <Chips
              label={t("statusLabel")}
              value={status}
              onChange={(v) => {
                setPage(1);
                setStatus(v as Status);
              }}
              options={(["", "open", "completed", "cancelled"] as const).map((s) => ({
                value: s,
                label: t(`statusFilter.${s || "all"}`),
              }))}
              testid="orders-status"
            />
            <Chips
              label={t("methodLabel")}
              value={method}
              onChange={(v) => {
                setPage(1);
                setMethod(v as Method);
              }}
              options={(["", "CASH", "CARD"] as const).map((m) => ({
                value: m,
                label: t(`method.${m || "all"}`),
              }))}
              testid="orders-method"
            />
            {branches.length > 1 ? (
              <label className="flex items-center gap-2">
                <span className="text-muted-foreground">{t("branch")}</span>
                <select
                  className="h-9 rounded-md border border-border bg-background px-2"
                  value={branch}
                  onChange={(e) => {
                    setPage(1);
                    setBranch(e.target.value);
                  }}
                  data-testid="orders-branch"
                >
                  <option value="">{t("allBranches")}</option>
                  {branches.map((b) => (
                    <option key={b.code} value={b.code}>
                      {b.name}
                    </option>
                  ))}
                </select>
              </label>
            ) : null}
          </div>
          {customer ? (
            <p className="flex items-center gap-2 text-sm">
              <span
                className="rounded-full bg-tenant-accent/15 px-3 py-1"
                data-testid="orders-customer-filter"
              >
                {t("customerFilter", { name: list?.orders[0]?.customer_name ?? "…" })}
              </span>
              <button
                type="button"
                className="inline-flex items-center gap-1 text-muted-foreground hover:text-foreground"
                onClick={() => go({ customer: "" })}
              >
                <X className="size-4" aria-hidden="true" />
                {t("clearCustomer")}
              </button>
            </p>
          ) : null}
        </form>

        <section
          className="rounded-xl border border-border bg-background shadow-sm"
          aria-label={t("title")}
          data-testid="orders-list"
        >
          <div className="flex flex-wrap items-baseline justify-between gap-2 border-b border-border px-4 py-3">
            <p className="text-sm font-semibold" data-testid="orders-summary">
              {list
                ? t("summary", { count: list.count, total: money(list.total_minor) })
                : t("loading")}
            </p>
            {loading ? (
              <Loader2
                className="size-4 animate-spin text-muted-foreground"
                aria-label={t("loading")}
              />
            ) : null}
          </div>
          {failed ? (
            <p role="alert" className="p-4 text-sm text-destructive">
              {t("loadError")}
            </p>
          ) : list && list.orders.length === 0 ? (
            <p className="p-6 text-center text-sm text-muted-foreground" data-testid="orders-empty">
              {q || status || method || customer ? t("noMatch") : t("empty")}
            </p>
          ) : list ? (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-muted-foreground">
                  <tr className="border-b border-border">
                    <th className="px-4 py-2 font-medium">{t("col.number")}</th>
                    <th className="px-2 py-2 font-medium">{t("col.time")}</th>
                    <th className="px-2 py-2 font-medium">{t("col.customer")}</th>
                    <th className="px-2 py-2 text-right font-medium">{t("col.total")}</th>
                    <th className="px-2 py-2 font-medium">{t("col.payment")}</th>
                    <th className="px-2 py-2 text-right font-medium">{t("col.change")}</th>
                    <th className="px-4 py-2 font-medium">{t("col.status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {list.orders.map((o) => {
                    const st = statusOf(o.order_status, o.fulfillment_status);
                    return (
                      <tr
                        key={o.id}
                        className={cn(
                          "cursor-pointer border-b border-border last:border-0 hover:bg-muted/50",
                          selected === o.id && "bg-muted",
                        )}
                        onClick={() => go({ id: o.id })}
                        data-testid="orders-row"
                      >
                        <td className="px-4 py-2.5">
                          <button
                            type="button"
                            className="font-semibold tabular-nums underline-offset-2 hover:underline"
                            onClick={(e) => {
                              e.stopPropagation();
                              go({ id: o.id });
                            }}
                            aria-label={t("open", { number: o.number })}
                          >
                            #{o.number}
                          </button>
                          {showBranch ? (
                            <span className="block text-xs text-muted-foreground">
                              {o.branch_name}
                            </span>
                          ) : null}
                        </td>
                        <td className="px-2 py-2.5 whitespace-nowrap tabular-nums text-muted-foreground">
                          {multiDay ? `${day(o.business_date)} · ` : ""}
                          {time(o.placed_at)}
                        </td>
                        <td className="max-w-48 truncate px-2 py-2.5">
                          {o.customer_name ?? o.customer_label ?? (
                            <span className="text-muted-foreground">{t("noCustomer")}</span>
                          )}
                          <span className="ml-1 text-xs text-muted-foreground">
                            · {t("items", { count: o.items })}
                          </span>
                        </td>
                        <td className="px-2 py-2.5 text-right font-medium tabular-nums">
                          {money(o.total_minor)}
                        </td>
                        <td className="px-2 py-2.5">{o.method ? t(`method.${o.method}`) : "—"}</td>
                        <td className="px-2 py-2.5 text-right tabular-nums">
                          {o.method === "CASH" ? money(o.change_minor) : "—"}
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge status={st} label={t(`status.${st}`)} />
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {list.has_more || page > 1 ? (
                <div className="flex justify-between gap-2 border-t border-border px-4 py-3">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={page === 1}
                    onClick={() => setPage(page - 1)}
                  >
                    {t("prev")}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!list.has_more}
                    onClick={() => setPage(page + 1)}
                  >
                    {t("next")}
                  </Button>
                </div>
              ) : null}
            </div>
          ) : null}
        </section>
      </div>

      {selected ? (
        <OrderPanel
          key={selected}
          id={selected}
          onClose={() => go({ id: "" })}
          onCustomer={(id) => go({ customer: id, id: "" })}
          canAll={canAll}
        />
      ) : null}
    </div>
  );
}

function Chips({
  label,
  value,
  options,
  onChange,
  testid,
}: {
  label: string;
  value: string;
  options: { value: string; label: string }[];
  onChange: (v: string) => void;
  testid: string;
}) {
  return (
    <div className="flex items-center gap-2" role="group" aria-label={label} data-testid={testid}>
      <span className="text-muted-foreground">{label}</span>
      <div className="flex flex-wrap gap-1 rounded-lg bg-muted p-1">
        {options.map((o) => (
          <button
            key={o.value || "all"}
            type="button"
            aria-pressed={value === o.value}
            onClick={() => onChange(o.value)}
            className={cn(
              "rounded-md px-2.5 py-1 text-sm",
              value === o.value
                ? "bg-background font-medium shadow-sm"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function StatusBadge({ status, label }: { status: string; label: string }) {
  return (
    <span
      className={cn(
        "inline-flex rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        STATUS_STYLE[status] ?? "bg-muted",
      )}
      data-status={status}
    >
      {label}
    </span>
  );
}

function OrderPanel({
  id,
  onClose,
  onCustomer,
  canAll,
}: {
  id: string;
  onClose: () => void;
  onCustomer: (id: string) => void;
  canAll: boolean;
}) {
  const t = useTranslations("orders");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [detail, setDetail] = useState<Detail | null>(null);
  const [failed, setFailed] = useState<"missing" | "error" | null>(null);

  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, `/orders/${encodeURIComponent(id)}`)
      .then(async (res) => {
        if (cancelled) return;
        if (res.status === 404) return setFailed("missing");
        if (!res.ok) return setFailed("error");
        const data = (await res.json()) as Detail;
        if (!cancelled) setDetail(data);
      })
      .catch(() => {
        if (!cancelled) setFailed("error");
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, id]);

  const text = (v: Text | null) => (v ? (v[locale] ?? v["es-MX"] ?? "") : "");
  const money = (minor: number) => formatMoney(minor, detail?.order.currency ?? "MXN", locale);
  const when = (iso: string) =>
    new Intl.DateTimeFormat(locale, {
      day: "numeric",
      month: "short",
      hour: "numeric",
      minute: "2-digit",
    }).format(new Date(iso));

  const clock = (iso: string) =>
    new Intl.DateTimeFormat(locale, { hour: "numeric", minute: "2-digit" }).format(new Date(iso));
  const sameDay = (a: string, b: string) =>
    new Date(a).toDateString() === new Date(b).toDateString();

  let body: ReactNode;
  if (failed) {
    body = (
      <p role="alert" className="text-sm text-destructive">
        {failed === "missing" ? t("detail.missing") : t("loadError")}
      </p>
    );
  } else if (!detail) {
    body = (
      <Loader2 className="size-5 animate-spin text-muted-foreground" aria-label={t("loading")} />
    );
  } else {
    const o = detail.order;
    const st = statusOf(detail.order_status, o.fulfillment_status);
    // "Order completed" repeats the kitchen's "delivered"; keep one.
    const steps = detail.timeline.filter(
      (s) => !(s.machine === "ORDER" && s.to_status === "COMPLETED"),
    );
    body = (
      <div className="flex flex-col gap-5 text-sm">
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge status={st} label={t(`status.${st}`)} />
          <span className="text-muted-foreground">
            {when(o.placed_at)} · {o.branch_name} ·{" "}
            {o.fulfillment_type === "DINE_IN" ? t("detail.dineIn") : t("detail.takeaway")}
          </span>
        </div>

        {o.customer || o.customer_label ? (
          <div className="rounded-lg bg-muted/60 p-3" data-testid="order-customer">
            {o.customer ? (
              <>
                <p className="font-medium">
                  {o.customer.display_name}{" "}
                  <span className="font-mono text-xs text-muted-foreground">
                    {o.customer.customer_code}
                  </span>
                </p>
                <p className="text-muted-foreground">
                  {o.reward_redeemed ? `${t("detail.rewardUsed")} · ` : ""}
                  {t("detail.stamps", { count: o.stamps_earned })}
                </p>
                {canAll ? (
                  <button
                    type="button"
                    className="mt-1 text-sm font-medium text-tenant-accent underline-offset-2 hover:underline"
                    onClick={() => onCustomer(o.customer!.id)}
                    data-testid="order-customer-orders"
                  >
                    {t("detail.customerOrders")}
                  </button>
                ) : null}
              </>
            ) : (
              <p>
                {t("detail.nameOnCup")}: <span className="font-medium">{o.customer_label}</span>
              </p>
            )}
          </div>
        ) : null}

        <ul className="flex flex-col divide-y divide-border" data-testid="order-lines">
          {o.items.map((it, i) => (
            <li key={i} className="flex gap-3 py-2">
              <span className="w-6 shrink-0 font-semibold tabular-nums">{it.quantity}×</span>
              <div className="min-w-0 flex-1">
                <p className="font-medium">
                  {text(it.name)}
                  {it.variant ? (
                    <span className="text-muted-foreground"> · {text(it.variant)}</span>
                  ) : null}
                </p>
                {it.modifiers.length ? (
                  <p className="text-muted-foreground">
                    {it.modifiers
                      .map(
                        (m) =>
                          text(m.name) +
                          (m.price_delta_minor ? ` (+${money(m.price_delta_minor)})` : ""),
                      )
                      .join(", ")}
                  </p>
                ) : null}
                {it.note ? <p className="text-muted-foreground italic">“{it.note}”</p> : null}
              </div>
              <span className="tabular-nums">{money(it.line_total_minor)}</span>
            </li>
          ))}
        </ul>
        {o.notes ? (
          <p className="rounded-lg bg-muted/60 p-3">
            <span className="font-medium">{t("detail.notes")}:</span> {o.notes}
          </p>
        ) : null}

        <dl
          className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 border-t border-border pt-3"
          data-testid="order-totals"
        >
          <dt className="text-muted-foreground">{t("detail.subtotal")}</dt>
          <dd className="text-right tabular-nums">{money(o.subtotal_minor)}</dd>
          {o.discount_minor ? (
            <>
              <dt className="text-muted-foreground">
                {o.reward_redeemed ? t("detail.reward") : t("detail.discount")}
              </dt>
              <dd className="text-right tabular-nums">−{money(o.discount_minor)}</dd>
            </>
          ) : null}
          <dt className="font-semibold">{t("detail.total")}</dt>
          <dd className="text-right font-semibold tabular-nums">{money(o.total_minor)}</dd>
          <dt className="text-xs text-muted-foreground">{t("detail.tax")}</dt>
          <dd className="text-right text-xs text-muted-foreground tabular-nums">
            {money(o.tax_minor)}
          </dd>
        </dl>

        {o.payment ? (
          <dl
            className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 rounded-lg border border-border p-3"
            data-testid="order-payment"
          >
            <dt className="text-muted-foreground">{t("detail.paidWith")}</dt>
            <dd className="text-right font-medium">{t(`method.${o.payment.method}`)}</dd>
            {o.payment.method === "CASH" ? (
              <>
                <dt className="text-muted-foreground">{t("detail.received")}</dt>
                <dd className="text-right tabular-nums">
                  {money(o.payment.tendered_minor ?? o.payment.amount_minor)}
                </dd>
                <dt className="text-base font-semibold">{t("detail.change")}</dt>
                <dd
                  className="text-right text-base font-semibold tabular-nums"
                  data-testid="order-change"
                >
                  {money(o.payment.change_minor)}
                </dd>
              </>
            ) : null}
            {detail.cashier ? (
              <>
                <dt className="text-muted-foreground">{t("detail.chargedBy")}</dt>
                <dd className="text-right">{detail.cashier}</dd>
              </>
            ) : null}
          </dl>
        ) : null}

        <div>
          <h4 className="mb-2 font-semibold">{t("detail.timeline")}</h4>
          <ol className="flex flex-col gap-1.5" data-testid="order-timeline">
            {steps.map((s, i) => (
              <li key={i} className="flex gap-3">
                <span className="w-20 shrink-0 text-muted-foreground tabular-nums">
                  {sameDay(s.at, o.placed_at) ? clock(s.at) : when(s.at)}
                </span>
                <span>
                  {t(`step.${s.machine}_${s.to_status}`)}
                  {s.by ? <span className="text-muted-foreground"> · {s.by}</span> : null}
                </span>
              </li>
            ))}
          </ol>
        </div>
      </div>
    );
  }

  return (
    <aside
      className="h-fit rounded-xl border border-border bg-background p-5 shadow-sm xl:sticky xl:top-20"
      aria-label={detail ? t("detail.title", { number: detail.order.number }) : t("loading")}
      data-testid="order-detail"
    >
      <div className="mb-4 flex items-center justify-between gap-2">
        <button
          type="button"
          onClick={onClose}
          className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
          data-testid="order-detail-close"
        >
          <ChevronLeft className="size-4" aria-hidden="true" />
          {t("detail.back")}
        </button>
        <h3 className="text-lg font-semibold tabular-nums">
          {detail ? t("detail.title", { number: detail.order.number }) : ""}
        </h3>
      </div>
      {body}
    </aside>
  );
}
