"use client";

import { BarChart3, Table2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";

import { cn } from "@/lib/utils";

export type ProductRow = {
  name: Record<string, string>;
  variant: Record<string, string> | null;
  quantity: number;
  sales_minor: number;
};
type View = "chart" | "table";

const VIEW_KEY = "kf_report_top_products_view";
const CHART_ROWS = 10;

/** Reportes → Productos más vendidos, as ranked bars with quick facts or as the table. */
export function TopProducts({
  rows,
  discountMinor,
  money,
  text,
}: {
  rows: ProductRow[];
  discountMinor: number;
  money: (minor: number) => string;
  text: (v: Record<string, string>) => string;
}) {
  const t = useTranslations("reports.sales");
  // A preference of this device, not a credential.
  const [view, setView] = useState<View>(() =>
    typeof window !== "undefined" && localStorage.getItem(VIEW_KEY) === "table" ? "table" : "chart",
  );
  const choose = (next: View) => {
    setView(next);
    localStorage.setItem(VIEW_KEY, next);
  };
  const label = (p: ProductRow) => text(p.name) + (p.variant ? ` · ${text(p.variant)}` : "");

  const ranked = [...rows].sort((a, b) => b.sales_minor - a.sales_minor);
  const productSales = ranked.reduce((s, p) => s + p.sales_minor, 0);
  const units = ranked.reduce((s, p) => s + p.quantity, 0);
  const top3 = ranked.slice(0, 3).reduce((s, p) => s + p.sales_minor, 0);
  const top3Share = productSales > 0 ? Math.round((top3 / productSales) * 100) : 0;
  const shown = ranked.slice(0, CHART_ROWS);
  const max = shown[0]?.sales_minor ?? 0;

  return (
    <section
      className="rounded-xl border border-border bg-background p-5 shadow-sm"
      aria-label={t("byProduct")}
      data-testid="report-by-product"
    >
      <div className="mb-3 flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">{t("byProduct")}</h3>
        <div
          className="flex rounded-lg bg-muted p-0.5"
          role="radiogroup"
          aria-label={t("view")}
          data-testid="report-by-product-view"
        >
          {(
            [
              ["chart", BarChart3],
              ["table", Table2],
            ] as const
          ).map(([v, Icon]) => (
            <button
              key={v}
              type="button"
              role="radio"
              aria-checked={view === v}
              onClick={() => choose(v)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs",
                view === v ? "bg-background font-medium shadow-sm" : "text-muted-foreground",
              )}
            >
              <Icon className="size-3.5" aria-hidden="true" />
              {t(`views.${v}`)}
            </button>
          ))}
        </div>
      </div>

      {rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("empty")}</p>
      ) : view === "chart" ? (
        <div className="flex flex-col gap-4" data-testid="report-by-product-chart">
          <dl className="grid grid-cols-3 gap-2">
            <Fact label={t("kpi.best")} value={label(ranked[0]!)} testid="kpi-best" small />
            <Fact label={t("kpi.units")} value={String(units)} testid="kpi-units" />
            <Fact label={t("kpi.top3")} value={`${top3Share} %`} testid="kpi-top3" />
          </dl>
          <ol className="flex flex-col gap-2.5">
            {shown.map((p, i) => {
              const pct = max > 0 ? Math.max(1, (p.sales_minor / max) * 100) : 0;
              const name = label(p);
              return (
                <li
                  key={i}
                  className="group"
                  title={`${name}: ${money(p.sales_minor)} · ${t("units", { count: p.quantity })}`}
                  data-testid="report-bar"
                >
                  <div className="flex items-baseline gap-2 text-sm">
                    <span className="w-5 shrink-0 text-xs text-muted-foreground tabular-nums">
                      {i + 1}
                    </span>
                    <span className="min-w-0 flex-1 truncate">{name}</span>
                    <span className="shrink-0 text-xs text-muted-foreground tabular-nums">
                      {t("units", { count: p.quantity })}
                    </span>
                    <span className="w-24 shrink-0 text-right font-medium tabular-nums">
                      {money(p.sales_minor)}
                    </span>
                  </div>
                  <div className="mt-1 ml-7 h-2.5 rounded-sm bg-muted/60">
                    <div
                      className="h-full rounded-r-[4px] bg-tenant-primary transition dark:bg-tenant-accent-[width] group-hover:opacity-80"
                      style={{ width: `${pct}%` }}
                      aria-hidden="true"
                    />
                  </div>
                </li>
              );
            })}
          </ol>
          {ranked.length > CHART_ROWS ? (
            <p className="text-xs text-muted-foreground">
              {t("moreInTable", { count: ranked.length - CHART_ROWS })}
            </p>
          ) : null}
          <Discounts discountMinor={discountMinor} money={money} />
        </div>
      ) : (
        <table className="w-full text-sm" data-testid="report-by-product-table">
          <thead>
            <tr className="text-left text-xs text-muted-foreground">
              <th className="pb-2 font-medium">{t("product")}</th>
              <th className="pb-2 text-right font-medium">{t("qty")}</th>
              <th className="pb-2 text-right font-medium">{t("amount")}</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {ranked.map((p, i) => (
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
          {discountMinor > 0 ? (
            <tfoot className="border-t border-border text-muted-foreground">
              <tr data-testid="report-discounts">
                <td className="pt-2" colSpan={2}>
                  {t("discounts")}
                </td>
                <td className="pt-2 text-right tabular-nums">−{money(discountMinor)}</td>
              </tr>
              <tr>
                <td className="pt-1 text-xs" colSpan={3}>
                  {t("discountsHint")}
                </td>
              </tr>
            </tfoot>
          ) : null}
        </table>
      )}
    </section>
  );
}

function Fact({
  label,
  value,
  testid,
  small,
}: {
  label: string;
  value: string;
  testid: string;
  small?: boolean;
}) {
  return (
    <div className="min-w-0 rounded-lg bg-muted/60 p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd
        className={cn(
          "mt-0.5 truncate font-semibold tabular-nums",
          small ? "text-sm leading-6" : "text-lg leading-6",
        )}
        title={value}
        data-testid={testid}
      >
        {value}
      </dd>
    </div>
  );
}

function Discounts({
  discountMinor,
  money,
}: {
  discountMinor: number;
  money: (minor: number) => string;
}) {
  const t = useTranslations("reports.sales");
  if (discountMinor <= 0) return null;
  return (
    <div className="border-t border-border pt-2 text-sm text-muted-foreground">
      <p className="flex justify-between" data-testid="report-discounts">
        <span>{t("discounts")}</span>
        <span className="tabular-nums">−{money(discountMinor)}</span>
      </p>
      <p className="mt-1 text-xs">{t("discountsHint")}</p>
    </div>
  );
}
