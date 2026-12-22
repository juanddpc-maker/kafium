"use client";

import { Download, Loader2, UserRoundX } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type ReactNode } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { csvCell } from "@/lib/csv";
import { formatMoney } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

import { CustomDates, defaultCustom, type Dates, yearDates } from "./period";

type CustomerRow = {
  id: string;
  name: string;
  code: string;
  visits: number;
  spent_minor: number;
  avg_ticket_minor: number;
  monthly_avg_minor: number;
  visits_per_month: number;
  first_visit: string;
  last_visit: string;
  favourite: Record<string, string> | null;
  balance_stamps: number;
  rewards_in_period: number;
  rewards_redeemed: number;
};
type InactiveRow = {
  id: string;
  name: string;
  code: string;
  last_visit: string;
  days_away: number;
  lifetime_spent_minor: number;
  lifetime_visits: number;
};
type Report = {
  date_from: string;
  date_to: string;
  currency: string;
  summary: {
    sales_minor: number;
    club_sales_minor: number;
    club_orders: number;
    customers: number;
    new_customers: number;
    returning_customers: number;
    rewards_redeemed: number;
  };
  top: CustomerRow[];
  inactive: InactiveRow[];
};
type Range = "30d" | "90d" | "month" | "year" | "lastYear" | "custom";
type Sort = "spent" | "visits";

function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function rangeDates(range: Range, custom: Dates): { from: string; to: string } {
  if (range === "custom") return custom;
  if (range === "lastYear") return yearDates(1);
  const today = new Date();
  const from = new Date(today);
  if (range === "30d") from.setDate(today.getDate() - 29);
  if (range === "90d") from.setDate(today.getDate() - 89);
  if (range === "month") from.setDate(1);
  if (range === "year") from.setMonth(0, 1);
  return { from: isoDate(from), to: isoDate(today) };
}

/** Reportes → Clientes: who buys most, how often, monthly average, who stopped coming. */
export function CustomersReport({ branch, allBranches }: { branch: string; allBranches: boolean }) {
  const t = useTranslations("reports.customers");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [range, setRange] = useState<Range>("90d");
  const [custom, setCustom] = useState<Dates>(defaultCustom);
  const [sort, setSort] = useState<Sort>("spent");
  const [report, setReport] = useState<Report | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const { from, to } = rangeDates(range, custom);
    const q = new URLSearchParams({ from, to, sort });
    if (!allBranches && branch) q.set("branch", branch);
    authFetch(apiPrefix, `/reports/customers?${q.toString()}`)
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
  }, [apiPrefix, range, custom, sort, allBranches, branch]);

  const money = (minor: number) => formatMoney(minor, report?.currency ?? "MXN", locale);
  const text = (v: Record<string, string> | null) => (v ? (v[locale] ?? v["es-MX"] ?? "") : "—");
  const day = (iso: string) =>
    new Intl.DateTimeFormat(locale, { day: "numeric", month: "short", year: "2-digit" }).format(
      new Date(`${iso}T12:00:00`),
    );
  const share =
    report && report.summary.sales_minor > 0
      ? Math.round((report.summary.club_sales_minor / report.summary.sales_minor) * 100)
      : 0;

  function exportCsv() {
    if (!report) return;
    const head = [
      t("col.customer"),
      t("col.code"),
      t("col.visits"),
      t("col.spent"),
      t("col.avgTicket"),
      t("col.monthly"),
      t("col.perMonth"),
      t("col.lastVisit"),
      t("col.favourite"),
      t("col.stamps"),
      t("col.rewards"),
      t("col.rewardsPeriod"),
    ];
    const rows = report.top.map((r) => [
      r.name,
      r.code,
      r.visits,
      (r.spent_minor / 100).toFixed(2),
      (r.avg_ticket_minor / 100).toFixed(2),
      (r.monthly_avg_minor / 100).toFixed(2),
      r.visits_per_month,
      r.last_visit,
      text(r.favourite),
      r.balance_stamps,
      r.rewards_redeemed,
      r.rewards_in_period,
    ]);
    const csv = [head, ...rows].map((row) => row.map(csvCell).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `clientes-${report.date_from}-${report.date_to}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section className="flex flex-col gap-4" aria-label={t("title")} data-testid="customers-report">
      <div className="flex flex-wrap items-center gap-3">
        <div className="mr-auto">
          <h2 className="text-lg font-semibold">{t("title")}</h2>
          <p className="text-sm text-muted-foreground">{t("desc")}</p>
        </div>
        <Segmented
          label={t("range")}
          value={range}
          options={(["30d", "90d", "month", "year", "lastYear", "custom"] as const).map((r) => ({
            value: r,
            label: t(`ranges.${r}`),
          }))}
          onChange={setRange}
        />
        {range === "custom" ? (
          <div className="flex w-full justify-end">
            <CustomDates value={custom} onChange={setCustom} />
          </div>
        ) : null}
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
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <Stat
              label={t("clubSales")}
              value={money(report.summary.club_sales_minor)}
              hint={t("clubShare", { pct: share })}
              testid="customers-club-sales"
            />
            <Stat
              label={t("buyers")}
              value={String(report.summary.customers)}
              hint={t("clubOrders", { count: report.summary.club_orders })}
              testid="customers-buyers"
            />
            <Stat
              label={t("newCustomers")}
              value={String(report.summary.new_customers)}
              hint={t("newHint")}
              testid="customers-new"
            />
            <Stat
              label={t("returning")}
              value={String(report.summary.returning_customers)}
              hint={t("returningHint")}
              testid="customers-returning"
            />
            <Stat
              label={t("rewards")}
              value={String(report.summary.rewards_redeemed)}
              hint={t("rewardsHint")}
              testid="customers-rewards"
            />
          </div>

          <Panel
            title={t("top")}
            action={
              <div className="flex flex-wrap items-center gap-2">
                <Segmented
                  label={t("sortBy")}
                  value={sort}
                  options={[
                    { value: "spent", label: t("sort.spent") },
                    { value: "visits", label: t("sort.visits") },
                  ]}
                  onChange={setSort}
                />
                <Button
                  size="sm"
                  variant="outline"
                  onClick={exportCsv}
                  disabled={report.top.length === 0}
                  data-testid="customers-export"
                >
                  <Download className="size-4" aria-hidden="true" />
                  {t("export")}
                </Button>
              </div>
            }
          >
            {report.top.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("empty")}</p>
            ) : (
              <div className="-mx-5 overflow-x-auto px-5">
                <table className="w-full min-w-[760px] text-sm" data-testid="customers-top">
                  <thead>
                    <tr className="text-left text-xs text-muted-foreground">
                      <th className="pb-2 font-medium">{t("col.customer")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.visits")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.spent")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.avgTicket")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.monthly")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.perMonth")}</th>
                      <th className="pb-2 pl-4 font-medium">{t("col.lastVisit")}</th>
                      <th className="pb-2 font-medium">{t("col.favourite")}</th>
                      <th className="pb-2 text-right font-medium">{t("col.stamps")}</th>
                      <th className="pb-2 pl-3 text-right font-medium" title={t("col.rewardsHint")}>
                        {t("col.rewards")}
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {report.top.map((r, i) => (
                      <tr key={r.id} data-testid="customers-row">
                        <td className="py-2 pr-3">
                          <span className="mr-2 text-xs tabular-nums text-muted-foreground">
                            {i + 1}
                          </span>
                          <span className="font-medium">{r.name}</span>
                          <span className="ml-2 font-mono text-xs text-muted-foreground">
                            {r.code}
                          </span>
                        </td>
                        <td className="py-2 text-right tabular-nums">{r.visits}</td>
                        <td className="py-2 text-right font-medium tabular-nums">
                          {money(r.spent_minor)}
                        </td>
                        <td className="py-2 text-right tabular-nums">
                          {money(r.avg_ticket_minor)}
                        </td>
                        <td className="py-2 text-right tabular-nums">
                          {money(r.monthly_avg_minor)}
                        </td>
                        <td className="py-2 text-right tabular-nums">
                          {r.visits_per_month.toLocaleString(locale)}
                        </td>
                        <td className="py-2 pl-4">{day(r.last_visit)}</td>
                        <td className="py-2">{text(r.favourite)}</td>
                        <td className="py-2 text-right tabular-nums">{r.balance_stamps}</td>
                        <td
                          className="py-2 pl-3 text-right tabular-nums"
                          title={t("rewardsCell", {
                            total: r.rewards_redeemed,
                            period: r.rewards_in_period,
                          })}
                          data-testid="customers-row-rewards"
                        >
                          {r.rewards_redeemed}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>

          <Panel title={t("inactive")}>
            <p className="-mt-2 mb-3 text-xs text-muted-foreground">{t("inactiveHint")}</p>
            {report.inactive.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("inactiveEmpty")}</p>
            ) : (
              <ul className="divide-y divide-border text-sm" data-testid="customers-inactive">
                {report.inactive.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
                    <UserRoundX className="size-4 text-muted-foreground" aria-hidden="true" />
                    <span className="font-medium">{r.name}</span>
                    <span className="font-mono text-xs text-muted-foreground">{r.code}</span>
                    <span className="ml-auto text-muted-foreground">
                      {t("away", { days: r.days_away, date: day(r.last_visit) })}
                    </span>
                    <span className="w-40 text-right tabular-nums">
                      {t("lifetime", {
                        spent: money(r.lifetime_spent_minor),
                        visits: r.lifetime_visits,
                      })}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </>
      )}
    </section>
  );
}

function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="flex rounded-lg bg-muted p-1" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "rounded-md px-3 py-1 text-sm",
            value === o.value ? "bg-background font-medium shadow-sm" : "text-muted-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Stat({
  label,
  value,
  hint,
  testid,
}: {
  label: string;
  value: string;
  hint: string;
  testid: string;
}) {
  return (
    <div className="rounded-xl border border-border bg-background p-4 shadow-sm">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums" data-testid={testid}>
        {value}
      </p>
      <p className="mt-0.5 text-xs text-muted-foreground">{hint}</p>
    </div>
  );
}

function Panel({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      className="rounded-xl border border-border bg-background p-5 shadow-sm"
      aria-label={title}
    >
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h3 className="mr-auto text-sm font-semibold">{title}</h3>
        {action}
      </div>
      {children}
    </section>
  );
}
