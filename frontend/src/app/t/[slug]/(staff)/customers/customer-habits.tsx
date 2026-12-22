"use client";

import { useLocale, useTranslations } from "next-intl";
import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { formatMoney } from "@/lib/money";
import { authFetch } from "@/lib/session";

type Habits = {
  orders: number;
  by_weekday: number[];
  by_daypart: Record<"morning" | "afternoon" | "evening", number>;
  by_month: [string, number][];
  top_weekday: number | null;
  top_daypart: "morning" | "afternoon" | "evening" | null;
  currency: string;
  year: number | null;
  years: number[];
  spent_minor: number;
  rewards_redeemed: number;
  last_reward_at: string | null;
};

const DAYPARTS = ["morning", "afternoon", "evening"] as const;
// 2024-01-01 was a Monday: day names in the user's language, Monday first.
const weekdayName = (i: number, locale: string, style: "long" | "narrow" | "short") =>
  new Intl.DateTimeFormat(locale, { weekday: style, timeZone: "UTC" }).format(
    new Date(Date.UTC(2024, 0, 1 + i)),
  );

/** "Suele venir los sábados por la mañana" plus its parts, for the POS panel too. */
export function useHabitSentence() {
  const t = useTranslations("habits");
  const locale = useLocale();
  return (weekday: number | null, daypart: string | null): string | null => {
    if (weekday === null && daypart === null) return null;
    // Plural day name: "los sábados" / "on Saturdays" ("lunes" is already plural).
    const name = weekday === null ? null : weekdayName(weekday, locale, "long");
    const day = name === null ? null : name.endsWith("s") ? name : `${name}s`;
    if (day && daypart) return t("usualBoth", { day, part: t(`partWhen.${daypart}`) });
    if (day) return t("usualDay", { day });
    return t("usualPart", { part: t(`partWhen.${daypart}`) });
  };
}

/** Clientes → a customer: which weekdays and times they come, and orders per month. */
export function CustomerHabits({ customerId }: { customerId: string }) {
  const t = useTranslations("habits");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const sentence = useHabitSentence();
  const [year, setYear] = useState<number | null>(null);
  const [habits, setHabits] = useState<Habits | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const query = year === null ? "" : `?year=${year}`;
    authFetch(apiPrefix, `/orders/customer-habits/${encodeURIComponent(customerId)}${query}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) return setFailed(true);
        const data = (await res.json()) as Habits;
        if (!cancelled) setHabits(data);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, customerId, year]);

  if (failed) return null;
  if (!habits) return <p className="text-sm text-muted-foreground">{t("loading")}</p>;

  const usual = sentence(habits.top_weekday, habits.top_daypart);
  const money = (minor: number) => formatMoney(minor, habits.currency, locale);
  const kpis: { label: string; value: string; hint?: string; testid: string }[] = [
    {
      label: t("kpi.rewards"),
      value: String(habits.rewards_redeemed),
      testid: "habits-kpi-rewards",
      hint: habits.last_reward_at
        ? t("kpi.lastReward", {
            date: new Intl.DateTimeFormat(locale, { dateStyle: "medium" }).format(
              new Date(habits.last_reward_at),
            ),
          })
        : t("kpi.noReward"),
    },
    { label: t("kpi.orders"), value: String(habits.orders), testid: "habits-kpi-orders" },
    { label: t("kpi.spent"), value: money(habits.spent_minor), testid: "habits-kpi-spent" },
    {
      label: t("kpi.avgTicket"),
      value: money(habits.orders ? Math.round(habits.spent_minor / habits.orders) : 0),
      testid: "habits-kpi-avg",
    },
  ];
  const maxDay = Math.max(1, ...habits.by_weekday);
  const maxMonth = Math.max(1, ...habits.by_month.map(([, n]) => n));
  const month = (key: string, style: "short" | "narrow") =>
    new Intl.DateTimeFormat(locale, { month: style, timeZone: "UTC" }).format(
      new Date(`${key}-15T12:00:00Z`),
    );

  return (
    <section className="flex flex-col gap-4" data-testid="customer-habits">
      {habits.years.length > 0 ? (
        <div
          className="flex flex-wrap items-center gap-2 text-sm"
          role="radiogroup"
          aria-label={t("yearLabel")}
          data-testid="habits-years"
        >
          <span className="text-muted-foreground">{t("yearLabel")}</span>
          <div className="flex flex-wrap gap-1 rounded-lg bg-muted p-1">
            {[null, ...habits.years].map((y) => (
              <button
                key={y ?? "all"}
                type="button"
                role="radio"
                aria-checked={year === y}
                onClick={() => setYear(y)}
                className={
                  year === y
                    ? "rounded-md bg-background px-3 py-1 font-medium shadow-sm"
                    : "rounded-md px-3 py-1 text-muted-foreground hover:text-foreground"
                }
              >
                {y ?? t("allTime")}
              </button>
            ))}
          </div>
        </div>
      ) : null}
      <dl className="grid grid-cols-2 gap-3 md:grid-cols-4" data-testid="habits-kpis">
        {kpis.map((k) => (
          <div key={k.testid} className="rounded-xl bg-muted/60 p-4">
            <dt className="text-sm text-muted-foreground">{k.label}</dt>
            <dd className="mt-1 text-2xl font-semibold tabular-nums" data-testid={k.testid}>
              {k.value}
            </dd>
            {k.hint ? <dd className="mt-0.5 text-xs text-muted-foreground">{k.hint}</dd> : null}
          </div>
        ))}
      </dl>
      <div>
        <p className="text-base text-muted-foreground" data-testid="habits-summary">
          {habits.orders === 0
            ? habits.year === null
              ? t("none")
              : t("noneInYear", { year: habits.year })
            : (usual ?? t("noPattern", { count: habits.orders }))}
        </p>
      </div>
      {habits.orders > 0 ? (
        <>
          <div className="grid gap-8 md:grid-cols-2">
            <figure>
              <figcaption className="mb-3 text-sm font-medium text-muted-foreground">
                {t("byWeekday")}
              </figcaption>
              <ol className="flex h-48 items-end gap-3" data-testid="habits-weekday">
                {habits.by_weekday.map((n, i) => (
                  <li
                    key={i}
                    className="flex h-full flex-1 flex-col items-center justify-end gap-1"
                    title={`${weekdayName(i, locale, "long")}: ${t("orders", { count: n })}`}
                  >
                    <span className="text-sm text-muted-foreground tabular-nums">{n || ""}</span>
                    <span
                      className="w-full max-w-14 rounded-t-[4px] bg-tenant-primary dark:bg-tenant-accent"
                      style={{ height: n ? `${(n / maxDay) * 70}%` : "2px", opacity: n ? 1 : 0.25 }}
                      aria-hidden="true"
                    />
                    <span
                      className={
                        i === habits.top_weekday
                          ? "text-sm font-semibold"
                          : "text-sm text-muted-foreground"
                      }
                    >
                      {weekdayName(i, locale, "short").replace(".", "")}
                    </span>
                  </li>
                ))}
              </ol>
            </figure>

            <figure>
              <figcaption className="mb-3 text-sm font-medium text-muted-foreground">
                {t("byDaypart")}
              </figcaption>
              <ul className="flex flex-col gap-1.5" data-testid="habits-daypart">
                {DAYPARTS.map((p) => {
                  const n = habits.by_daypart[p];
                  const pct = Math.round((n / habits.orders) * 100);
                  return (
                    <li
                      key={p}
                      className="grid grid-cols-[7rem_1fr_3.5rem] items-center gap-3 text-base"
                    >
                      <span className={p === habits.top_daypart ? "font-semibold" : undefined}>
                        {t(`part.${p}`)}
                      </span>
                      <span className="h-4 rounded-sm bg-muted/70">
                        <span
                          className="block h-full rounded-r-[4px] bg-tenant-primary dark:bg-tenant-accent"
                          style={{ width: `${pct}%` }}
                          aria-hidden="true"
                        />
                      </span>
                      <span className="text-right text-sm text-muted-foreground tabular-nums">
                        {pct} %
                      </span>
                    </li>
                  );
                })}
              </ul>
              <p className="mt-2 text-sm text-muted-foreground">{t("partsHint")}</p>
            </figure>
          </div>

          <figure>
            <figcaption className="mb-3 text-sm font-medium text-muted-foreground">
              {habits.year === null ? t("byMonth") : t("byMonthYear", { year: habits.year })}
            </figcaption>
            <ol className="flex h-32 items-end gap-2" data-testid="habits-month">
              {habits.by_month.map(([key, n]) => (
                <li
                  key={key}
                  className="flex h-full flex-1 flex-col items-center justify-end gap-1"
                  title={`${month(key, "short")} ${key.slice(0, 4)}: ${t("orders", { count: n })}`}
                >
                  <span
                    className="w-full rounded-t-[4px] bg-tenant-primary/70 dark:bg-tenant-accent/80"
                    style={{ height: n ? `${(n / maxMonth) * 75}%` : "2px", opacity: n ? 1 : 0.3 }}
                    aria-hidden="true"
                  />
                  <span className="text-xs text-muted-foreground">
                    {month(key, "short").replace(".", "")}
                  </span>
                </li>
              ))}
            </ol>
          </figure>
        </>
      ) : null}
    </section>
  );
}

/** "Cuándo viene" in a modal window (native <dialog>: focus trap, Esc closes). */
export function HabitsDialog({
  customer,
  onClose,
}: {
  customer: { id: string; name: string } | null;
  onClose: () => void;
}) {
  const t = useTranslations("habits");
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (customer && !dialog.open) dialog.showModal();
    if (!customer && dialog.open) dialog.close();
  }, [customer]);

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => {
        // A click on the backdrop (outside the panel) closes it.
        if (e.target === e.currentTarget) onClose();
      }}
      className="m-auto w-[min(56rem,calc(100vw-2rem))] rounded-2xl border border-border bg-background p-0 text-foreground shadow-xl backdrop:bg-foreground/40"
      aria-label={customer ? t("dialogTitle", { name: customer.name }) : t("title")}
      data-testid="habits-dialog"
    >
      {customer ? (
        <div className="flex max-h-[90vh] flex-col gap-5 overflow-y-auto p-8">
          <div className="flex items-start justify-between gap-3">
            <h2 className="text-2xl font-semibold">{t("dialogTitle", { name: customer.name })}</h2>
            <button
              type="button"
              onClick={onClose}
              className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label={t("close")}
              data-testid="habits-close"
            >
              <X className="size-5" aria-hidden="true" />
            </button>
          </div>
          <CustomerHabits key={customer.id} customerId={customer.id} />
        </div>
      ) : null}
    </dialog>
  );
}
