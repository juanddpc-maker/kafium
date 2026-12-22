"use client";

import { useTranslations } from "next-intl";

export type Dates = { from: string; to: string };

export function isoDate(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** January 1st to December 31st, `back` years ago (1 = last year). */
export function yearDates(back: number): Dates {
  const y = new Date().getFullYear() - back;
  return { from: `${y}-01-01`, to: `${y}-12-31` };
}

/** The last month, where "Elegir fechas" starts. */
export function defaultCustom(): Dates {
  const to = new Date();
  const from = new Date(to);
  from.setMonth(from.getMonth() - 1);
  return { from: isoDate(from), to: isoDate(to) };
}

/**
 * Two date boxes for "Elegir fechas". The API answers at most one year per
 * query, so "to" is kept within 365 days of "from".
 */
export function CustomDates({ value, onChange }: { value: Dates; onChange: (d: Dates) => void }) {
  const t = useTranslations("reports.period");
  const limit = (from: string) => {
    const d = new Date(`${from}T12:00:00`);
    d.setDate(d.getDate() + 365);
    return isoDate(d);
  };
  const box = "h-9 rounded-md border border-border bg-background px-2 text-sm";
  return (
    <span className="flex flex-wrap items-center gap-2 text-sm" data-testid="custom-dates">
      <input
        type="date"
        aria-label={t("from")}
        className={box}
        value={value.from}
        max={value.to}
        onChange={(e) => {
          const from = e.target.value;
          if (!from) return;
          const to = value.to > limit(from) ? limit(from) : value.to < from ? from : value.to;
          onChange({ from, to });
        }}
      />
      –
      <input
        type="date"
        aria-label={t("to")}
        className={box}
        value={value.to}
        min={value.from}
        max={limit(value.from)}
        onChange={(e) => e.target.value && onChange({ ...value, to: e.target.value })}
      />
      <span className="text-xs text-muted-foreground">{t("maxYear")}</span>
    </span>
  );
}
