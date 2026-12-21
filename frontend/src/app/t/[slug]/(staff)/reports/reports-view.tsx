"use client";

import { Banknote, CreditCard, Loader2, Lock, LockOpen, Receipt, ShoppingBag } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  type TooltipContentProps,
} from "recharts";
import type { NameType, ValueType } from "recharts/types/component/DefaultTooltipContent";

import { useSession } from "@/components/auth/session-gate";
import { BranchPicker, useBranch, type BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

import { CustomersReport } from "./customers-report";

type Report = {
  currency: string;
  date_from: string;
  date_to: string;
  totals: {
    orders: number;
    sales_minor: number;
    avg_ticket_minor: number;
    discount_minor: number;
    tax_minor: number;
    items: number;
  };
  by_day: { date: string; orders: number; sales_minor: number }[];
  by_hour: { hour: number; orders: number; sales_minor: number }[];
  by_product: {
    name: Record<string, string>;
    variant: Record<string, string> | null;
    quantity: number;
    sales_minor: number;
  }[];
  by_option: { name: Record<string, string>; quantity: number; sales_minor: number }[];
  by_method: { method: string; orders: number; total_minor: number }[];
};
type CashSession = {
  id: string;
  branch_name: string;
  status: "OPEN" | "CLOSED";
  opened_at: string;
  opened_by: string | null;
  opening_float_minor: number;
  closed_at: string | null;
  closed_by: string | null;
  cash_sales_minor: number;
  card_sales_minor: number;
  orders_count: number;
  expected_minor: number;
  counted_minor: number | null;
  difference_minor: number | null;
  note: string | null;
};
type CashView = { currency: string; open: CashSession | null; recent: CashSession[] };
type Range = "today" | "7d" | "30d" | "month";

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Date range for a preset; the API answers in the cafeteria's own business dates. */
function rangeDates(range: Range): { from: string; to: string } {
  const today = new Date();
  const from = new Date(today);
  if (range === "7d") from.setDate(today.getDate() - 6);
  if (range === "30d") from.setDate(today.getDate() - 29);
  if (range === "month") from.setDate(1);
  return { from: isoDate(from), to: isoDate(today) };
}

export function ReportsView({ slug, branches }: { slug: string; branches: BranchOption[] }) {
  const t = useTranslations("reports");
  const { me } = useSession();
  const canReports = me.permissions.includes("orders.read");
  const canCash = me.permissions.includes("cash.manage");
  const canCustomers = canReports && me.permissions.includes("customers.read");
  const [branch, setBranch] = useBranch(slug, branches);

  if (!canReports && !canCash) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-8">
      <BranchPicker branches={branches} value={branch} onChange={setBranch} />
      {canCash && branch ? <CashDrawer branch={branch} /> : null}
      {canReports ? <SalesReport branch={branch} /> : null}
      {canCustomers ? <CustomersReport branch={branch} allBranches /> : null}
    </div>
  );
}

function Stat({ label, value, testid }: { label: string; value: string; testid: string }) {
  return (
    <div className="rounded-xl border border-border bg-background p-4 shadow-sm">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums" data-testid={testid}>
        {value}
      </p>
    </div>
  );
}

function Panel({
  title,
  children,
  testid,
}: {
  title: string;
  children: ReactNode;
  testid?: string;
}) {
  return (
    <section
      className="rounded-xl border border-border bg-background p-5 shadow-sm"
      aria-label={title}
      data-testid={testid}
    >
      <h3 className="mb-3 text-sm font-semibold">{title}</h3>
      {children}
    </section>
  );
}

function SalesReport({ branch }: { branch: string }) {
  const t = useTranslations("reports");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [range, setRange] = useState<Range>("7d");
  const [allBranches, setAllBranches] = useState(true);
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const { from, to } = rangeDates(range);
    const q = new URLSearchParams({ from, to });
    if (!allBranches && branch) q.set("branch", branch);
    authFetch(apiPrefix, `/reports/sales?${q.toString()}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) return setFailed(true);
        const data = (await res.json()) as Report;
        if (!cancelled) {
          setReport(data);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, range, allBranches, branch]);

  const money = useCallback(
    (minor: number) => formatMoney(minor, report?.currency ?? "MXN", locale),
    [report?.currency, locale],
  );
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const dayLabel = useCallback(
    (iso: string) =>
      new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(
        new Date(`${iso}T12:00:00`),
      ),
    [locale],
  );
  const chartData = useMemo(
    () =>
      (report?.by_day ?? []).map((d) => ({
        label: dayLabel(d.date),
        pesos: d.sales_minor / 100,
        orders: d.orders,
        sales_minor: d.sales_minor,
      })),
    [report, dayLabel],
  );
  const maxHour = Math.max(1, ...(report?.by_hour ?? []).map((h) => h.sales_minor));

  return (
    <section
      className="flex flex-col gap-4"
      aria-label={t("sales.title")}
      data-testid="sales-report"
    >
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="mr-auto text-lg font-semibold">{t("sales.title")}</h2>
        <div
          className="flex rounded-lg bg-muted p-1"
          role="radiogroup"
          aria-label={t("sales.range")}
        >
          {(["today", "7d", "30d", "month"] as const).map((r) => (
            <button
              key={r}
              type="button"
              role="radio"
              aria-checked={range === r}
              onClick={() => setRange(r)}
              className={cn(
                "rounded-md px-3 py-1 text-sm",
                range === r ? "bg-background font-medium shadow-sm" : "text-muted-foreground",
              )}
            >
              {t(`sales.ranges.${r}`)}
            </button>
          ))}
        </div>
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={allBranches}
            onChange={(e) => setAllBranches(e.target.checked)}
          />
          {t("sales.allBranches")}
        </label>
      </div>

      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          {t("loadError")}
        </p>
      ) : !report ? (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          {t("loading")}
        </p>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label={t("sales.total")}
              value={money(report.totals.sales_minor)}
              testid="report-sales"
            />
            <Stat
              label={t("sales.orders")}
              value={String(report.totals.orders)}
              testid="report-orders"
            />
            <Stat
              label={t("sales.avgTicket")}
              value={money(report.totals.avg_ticket_minor)}
              testid="report-avg"
            />
            <Stat
              label={t("sales.tax")}
              value={money(report.totals.tax_minor)}
              testid="report-tax"
            />
          </div>

          {report.by_day.length > 1 ? (
            <Panel title={t("sales.byDay")} testid="report-by-day">
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
                    <CartesianGrid vertical={false} stroke="var(--border)" />
                    <XAxis
                      dataKey="label"
                      tickLine={false}
                      axisLine={false}
                      tick={{ fill: "var(--muted-foreground)", fontSize: 12 }}
                      interval="preserveStartEnd"
                      minTickGap={12}
                    />
                    <YAxis
                      tickLine={false}
                      axisLine={false}
                      width={64}
                      tick={{ fill: "var(--muted-foreground)", fontSize: 12 }}
                      tickFormatter={(v: number) => money(Math.round(v * 100))}
                    />
                    <Tooltip
                      cursor={{ fill: "var(--muted)" }}
                      content={(props: TooltipContentProps<ValueType, NameType>) => {
                        const p = props.payload?.[0]?.payload as
                          (typeof chartData)[number] | undefined;
                        if (!props.active || !p) return null;
                        return (
                          <div className="rounded-lg border border-border bg-background px-3 py-2 text-xs shadow-md">
                            <p className="font-medium">{p.label}</p>
                            <p className="tabular-nums">{money(p.sales_minor)}</p>
                            <p className="text-muted-foreground">
                              {t("sales.ordersCount", { count: p.orders })}
                            </p>
                          </div>
                        );
                      }}
                    />
                    <Bar
                      dataKey="pesos"
                      fill="var(--tenant-primary)"
                      radius={[4, 4, 0, 0]}
                      maxBarSize={40}
                    />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </Panel>
          ) : null}

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title={t("sales.byProduct")} testid="report-by-product">
              {report.by_product.length === 0 ? (
                <p className="text-sm text-muted-foreground">{t("sales.empty")}</p>
              ) : (
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground">
                      <th className="pb-2 font-medium">{t("sales.product")}</th>
                      <th className="pb-2 text-right font-medium">{t("sales.qty")}</th>
                      <th className="pb-2 text-right font-medium">{t("sales.amount")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.by_product.map((p, i) => (
                      <tr key={i}>
                        <td className="py-1.5">
                          {text(p.name)}
                          {p.variant ? (
                            <span className="text-muted-foreground"> · {text(p.variant)}</span>
                          ) : null}
                        </td>
                        <td className="py-1.5 text-right tabular-nums">{p.quantity}</td>
                        <td className="py-1.5 text-right tabular-nums">{money(p.sales_minor)}</td>
                      </tr>
                    ))}
                  </tbody>
                  {report.totals.discount_minor > 0 ? (
                    <tfoot className="border-t border-border text-muted-foreground">
                      <tr data-testid="report-discounts">
                        <td className="pt-2" colSpan={2}>
                          {t("sales.discounts")}
                        </td>
                        <td className="pt-2 text-right tabular-nums">
                          −{money(report.totals.discount_minor)}
                        </td>
                      </tr>
                      <tr>
                        <td className="pt-1 text-xs" colSpan={3}>
                          {t("sales.discountsHint")}
                        </td>
                      </tr>
                    </tfoot>
                  ) : null}
                </table>
              )}
            </Panel>

            <div className="flex flex-col gap-4">
              <Panel title={t("sales.byMethod")} testid="report-by-method">
                {report.by_method.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t("sales.empty")}</p>
                ) : (
                  <ul className="flex flex-col gap-2 text-sm">
                    {report.by_method.map((m) => (
                      <li key={m.method} className="flex items-center gap-2">
                        {m.method === "CASH" ? (
                          <Banknote className="size-4 text-muted-foreground" aria-hidden="true" />
                        ) : (
                          <CreditCard className="size-4 text-muted-foreground" aria-hidden="true" />
                        )}
                        <span className="flex-1">{t(`methods.${m.method}`)}</span>
                        <span className="text-muted-foreground">
                          {t("sales.ordersCount", { count: m.orders })}
                        </span>
                        <span className="w-24 text-right font-medium tabular-nums">
                          {money(m.total_minor)}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              <Panel title={t("sales.byHour")} testid="report-by-hour">
                {report.by_hour.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{t("sales.empty")}</p>
                ) : (
                  <ul className="flex flex-col gap-1 text-xs">
                    {report.by_hour.map((h) => (
                      <li
                        key={h.hour}
                        className="grid grid-cols-[3rem_1fr_5.5rem] items-center gap-2"
                        title={t("sales.ordersCount", { count: h.orders })}
                      >
                        <span className="tabular-nums text-muted-foreground">
                          {String(h.hour).padStart(2, "0")}:00
                        </span>
                        <span className="h-3 rounded-sm bg-muted">
                          <span
                            className="block h-3 rounded-sm bg-tenant-primary"
                            style={{ width: `${Math.max(2, (h.sales_minor / maxHour) * 100)}%` }}
                          />
                        </span>
                        <span className="text-right tabular-nums">{money(h.sales_minor)}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              {report.by_option.length > 0 ? (
                <Panel title={t("sales.byOption")}>
                  <ul className="flex flex-col gap-1 text-sm">
                    {report.by_option.map((o, i) => (
                      <li key={i} className="flex justify-between gap-2">
                        <span>{text(o.name)}</span>
                        <span className="tabular-nums text-muted-foreground">
                          {o.quantity} · {money(o.sales_minor)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </Panel>
              ) : null}
            </div>
          </div>
        </>
      )}
    </section>
  );
}

function CashDrawer({ branch }: { branch: string }) {
  const t = useTranslations("reports");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [view, setView] = useState<CashView | null>(null);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [attemptKey, setAttemptKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const fetchView = useCallback(async (): Promise<CashView | null> => {
    try {
      const res = await authFetch(apiPrefix, `/cash?branch=${encodeURIComponent(branch)}`);
      return res.ok ? ((await res.json()) as CashView) : null;
    } catch {
      return null;
    }
  }, [apiPrefix, branch]);

  useEffect(() => {
    let cancelled = false;
    fetchView().then((v) => {
      if (!cancelled) setView(v);
    });
    return () => {
      cancelled = true;
    };
  }, [fetchView]);

  const money = (minor: number) => formatMoney(minor, view?.currency ?? "MXN", locale);
  const when = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(
      new Date(iso),
    );

  async function submit(path: string, body: unknown) {
    const key = attemptKey ?? newUuid();
    setAttemptKey(key);
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(apiPrefix, path, {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify(body),
      });
      if (res.ok) {
        setAmount("");
        setNote("");
        setAttemptKey(null);
        setView(await fetchView());
        return;
      }
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      const known = ["cash.already_open", "cash.already_closed", "cash.not_found"];
      setError(
        known.includes(code)
          ? t(`cash.errors.${code.replaceAll(".", "_")}`)
          : t("cash.errors.generic"),
      );
      setAttemptKey(null);
      setView(await fetchView());
    } catch {
      setError(t("cash.errors.generic")); // keep the key: retrying is safe
    } finally {
      setBusy(false);
    }
  }

  function onOpen() {
    const minor = parseToMinor(amount.trim() === "" ? "0" : amount);
    if (minor === null) return setError(t("cash.errors.amount"));
    void submit("/cash/open", { branch_code: branch, opening_float_minor: minor });
  }

  function onClose(session: CashSession) {
    const minor = parseToMinor(amount);
    if (minor === null) return setError(t("cash.errors.amount"));
    void submit(`/cash/${session.id}/close`, { counted_minor: minor, note: note.trim() || null });
  }

  const open = view?.open ?? null;
  const counted = parseToMinor(amount);
  const preview = open && counted !== null ? counted - open.expected_minor : null;

  return (
    <section
      className="rounded-xl border border-border bg-background shadow-sm"
      aria-label={t("cash.title")}
      data-testid="cash-drawer"
    >
      <header className="flex items-start gap-3 border-b border-border px-5 py-4">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-tenant-accent/15 text-tenant-accent">
          <Receipt className="size-4" aria-hidden="true" />
        </span>
        <div className="flex-1">
          <h2 className="text-base font-semibold">{t("cash.title")}</h2>
          <p className="text-sm text-muted-foreground">{t("cash.desc")}</p>
        </div>
        <span
          className={cn(
            "inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium",
            open ? "bg-success/15 text-success" : "bg-muted text-muted-foreground",
          )}
          data-testid="cash-status"
        >
          {open ? (
            <LockOpen className="size-3.5" aria-hidden="true" />
          ) : (
            <Lock className="size-3.5" aria-hidden="true" />
          )}
          {open ? t("cash.isOpen") : t("cash.isClosed")}
        </span>
      </header>

      <div className="flex flex-col gap-5 p-5">
        {!view ? (
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            {t("loading")}
          </p>
        ) : open ? (
          <>
            <p className="text-sm text-muted-foreground">
              {t("cash.openedBy", { who: open.opened_by ?? "—", when: when(open.opened_at) })}
            </p>
            <dl className="grid gap-3 sm:grid-cols-4">
              {[
                ["float", open.opening_float_minor],
                ["cashSales", open.cash_sales_minor],
                ["cardSales", open.card_sales_minor],
                ["expected", open.expected_minor],
              ].map(([k, v]) => (
                <div key={k as string} className="rounded-lg bg-muted/40 p-3">
                  <dt className="text-xs text-muted-foreground">{t(`cash.${k as string}`)}</dt>
                  <dd
                    className="text-lg font-semibold tabular-nums"
                    data-testid={`cash-${k as string}`}
                  >
                    {money(v as number)}
                  </dd>
                </div>
              ))}
            </dl>
            <div className="grid gap-3 sm:grid-cols-[200px_1fr_auto] sm:items-end">
              <label className="flex flex-col gap-1 text-sm font-medium">
                {t("cash.counted")}
                <input
                  className={inputClass}
                  inputMode="decimal"
                  value={amount}
                  placeholder={money(open.expected_minor)}
                  onChange={(e) => {
                    setAmount(e.target.value);
                    setAttemptKey(null);
                  }}
                  data-testid="cash-counted"
                />
              </label>
              <label className="flex flex-col gap-1 text-sm font-medium">
                {t("cash.note")}
                <input
                  className={inputClass}
                  value={note}
                  maxLength={300}
                  placeholder={t("cash.notePlaceholder")}
                  onChange={(e) => setNote(e.target.value)}
                />
              </label>
              <Button
                disabled={busy || counted === null}
                onClick={() => onClose(open)}
                data-testid="cash-close"
              >
                {t("cash.close")}
              </Button>
            </div>
            {preview !== null ? (
              <p
                className={cn(
                  "text-sm font-medium",
                  preview === 0
                    ? "text-success"
                    : preview < 0
                      ? "text-destructive"
                      : "text-warning",
                )}
                data-testid="cash-preview"
              >
                {preview === 0
                  ? t("cash.exact")
                  : preview < 0
                    ? t("cash.short", { amount: money(-preview) })
                    : t("cash.over", { amount: money(preview) })}
              </p>
            ) : null}
          </>
        ) : (
          <div className="grid gap-3 sm:grid-cols-[200px_auto] sm:items-end">
            <label className="flex flex-col gap-1 text-sm font-medium">
              {t("cash.float")}
              <input
                className={inputClass}
                inputMode="decimal"
                value={amount}
                placeholder="500.00"
                onChange={(e) => {
                  setAmount(e.target.value);
                  setAttemptKey(null);
                }}
                data-testid="cash-float-input"
              />
            </label>
            <Button disabled={busy} onClick={onOpen} data-testid="cash-open">
              {t("cash.open")}
            </Button>
          </div>
        )}

        {error ? (
          <p role="alert" className="text-sm text-destructive" data-testid="cash-error">
            {error}
          </p>
        ) : null}

        {view && view.recent.length > 0 ? (
          <div>
            <h3 className="mb-2 text-sm font-semibold">{t("cash.history")}</h3>
            <div className="overflow-x-auto">
              <table className="w-full text-sm" data-testid="cash-history">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground">
                    <th className="pb-2 font-medium">{t("cash.closedAt")}</th>
                    <th className="pb-2 font-medium">{t("cash.by")}</th>
                    <th className="pb-2 text-right font-medium">{t("cash.expected")}</th>
                    <th className="pb-2 text-right font-medium">{t("cash.counted")}</th>
                    <th className="pb-2 text-right font-medium">{t("cash.difference")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {view.recent.map((s) => (
                    <tr key={s.id}>
                      <td className="py-1.5">{s.closed_at ? when(s.closed_at) : "—"}</td>
                      <td className="py-1.5">{s.closed_by ?? "—"}</td>
                      <td className="py-1.5 text-right tabular-nums">{money(s.expected_minor)}</td>
                      <td className="py-1.5 text-right tabular-nums">
                        {money(s.counted_minor ?? 0)}
                      </td>
                      <td
                        className={cn(
                          "py-1.5 text-right font-medium tabular-nums",
                          (s.difference_minor ?? 0) < 0 && "text-destructive",
                        )}
                        title={s.note ?? undefined}
                      >
                        {money(s.difference_minor ?? 0)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : null}
        <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <ShoppingBag className="size-3.5" aria-hidden="true" />
          {t("cash.how")}
        </p>
      </div>
    </section>
  );
}
