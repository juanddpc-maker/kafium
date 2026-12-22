"use client";

import { Download, Lock, X } from "lucide-react";
import Link from "next/link";
import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { csvCell } from "@/lib/csv";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

import { CustomDates, defaultCustom, type Dates, isoDate, yearDates } from "./period";

type Session = {
  id: string;
  branch_name: string;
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
  corrections_minor: number;
  corrections_count: number;
  adjusted_difference_minor: number | null;
};
type Correction = {
  id: string;
  amount_minor: number;
  reason: string;
  created_at: string;
  created_by: string | null;
};
type History = {
  currency: string;
  date_from: string;
  date_to: string;
  sessions: Session[];
  truncated: boolean;
  counted_minor: number;
  expected_minor: number;
  difference_minor: number;
  adjusted_difference_minor: number;
};
type Detail = {
  currency: string;
  session: Session;
  orders: {
    id: string;
    order_number: number;
    status: string;
    paid_at: string;
    cash_minor: number;
    card_minor: number;
  }[];
  corrections: Correction[];
};
type Range = "30d" | "month" | "lastYear" | "custom";

function rangeDates(range: Range, custom: Dates): Dates {
  if (range === "custom") return custom;
  if (range === "lastYear") return yearDates(1);
  const today = new Date();
  const from = new Date(today);
  if (range === "30d") from.setDate(today.getDate() - 29);
  if (range === "month") from.setDate(1);
  return { from: isoDate(from), to: isoDate(today) };
}

/**
 * Past cortes de caja: every closed drawer in a period, with the orders paid
 * during it. Read-only by design: a closed corte is never edited or deleted.
 */
export function CashHistory({ slug, branch }: { slug: string; branch: string }) {
  const t = useTranslations("reports.cashHistory");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [range, setRange] = useState<Range>("30d");
  const [custom, setCustom] = useState<Dates>(defaultCustom);
  const [allBranches, setAllBranches] = useState(true);
  const [onlyDiff, setOnlyDiff] = useState(false);
  const [history, setHistory] = useState<History | null>(null);
  const [failed, setFailed] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const { from, to } = rangeDates(range, custom);
    const q = new URLSearchParams({ from, to });
    if (!allBranches && branch) q.set("branch", branch);
    if (onlyDiff) q.set("only_diff", "true");
    authFetch(apiPrefix, `/reports/cash-sessions?${q.toString()}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) return setFailed(true);
        const data = (await res.json()) as History;
        if (!cancelled) {
          setHistory(data);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, range, custom, allBranches, onlyDiff, branch, reload]);

  const money = (minor: number) => formatMoney(minor, history?.currency ?? "MXN", locale);
  const when = (iso: string | null) =>
    iso
      ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(
          new Date(iso),
        )
      : "—";

  function exportCsv() {
    if (!history) return;
    const head = [
      t("col.branch"),
      t("col.openedAt"),
      t("col.openedBy"),
      t("col.closedAt"),
      t("col.closedBy"),
      t("col.float"),
      t("col.cash"),
      t("col.card"),
      t("col.orders"),
      t("col.expected"),
      t("col.counted"),
      t("col.difference"),
      t("col.note"),
      t("col.corrections"),
      t("col.adjusted"),
    ];
    const pesos = (m: number | null) => ((m ?? 0) / 100).toFixed(2);
    const rows = history.sessions.map((s) => [
      s.branch_name,
      s.opened_at,
      s.opened_by ?? "",
      s.closed_at ?? "",
      s.closed_by ?? "",
      pesos(s.opening_float_minor),
      pesos(s.cash_sales_minor),
      pesos(s.card_sales_minor),
      String(s.orders_count),
      pesos(s.expected_minor),
      pesos(s.counted_minor),
      pesos(s.difference_minor),
      s.note ?? "",
      pesos(s.corrections_minor),
      pesos(s.adjusted_difference_minor),
    ]);
    const csv = [head, ...rows].map((row) => row.map(csvCell).join(",")).join("\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `cortes-${history.date_from}-${history.date_to}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <section
      className="flex flex-col gap-4 rounded-xl border border-border bg-background p-5 shadow-sm"
      aria-label={t("title")}
      data-testid="cash-history-report"
    >
      <div className="flex flex-wrap items-center gap-3">
        <div className="mr-auto">
          <h2 className="text-lg font-semibold">{t("title")}</h2>
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
            <Lock className="size-3.5" aria-hidden="true" />
            {t("desc")}
          </p>
        </div>
        <div className="flex rounded-lg bg-muted p-1" role="radiogroup" aria-label={t("range")}>
          {(["30d", "month", "lastYear", "custom"] as const).map((r) => (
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
              {t(`ranges.${r}`)}
            </button>
          ))}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-4 text-sm">
        {range === "custom" ? <CustomDates value={custom} onChange={setCustom} /> : null}
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={allBranches}
            onChange={(e) => setAllBranches(e.target.checked)}
          />
          {t("allBranches")}
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={onlyDiff}
            onChange={(e) => setOnlyDiff(e.target.checked)}
            data-testid="cash-only-diff"
          />
          {t("onlyDiff")}
        </label>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="ml-auto"
          onClick={exportCsv}
          disabled={!history || history.sessions.length === 0}
        >
          <Download className="size-4" aria-hidden="true" />
          {t("export")}
        </Button>
      </div>

      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          {t("loadError")}
        </p>
      ) : !history ? null : history.sessions.length === 0 ? (
        <p className="text-sm text-muted-foreground" data-testid="cash-history-empty">
          {t("empty")}
        </p>
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-4">
            <Fact label={t("count")} value={String(history.sessions.length)} testid="cash-count" />
            <Fact label={t("col.expected")} value={money(history.expected_minor)} />
            <Fact label={t("col.counted")} value={money(history.counted_minor)} />
            <Fact
              label={t("totalDifference")}
              value={money(history.adjusted_difference_minor)}
              tone={history.adjusted_difference_minor}
              testid="cash-total-diff"
            />
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm" data-testid="cash-history-table">
              <thead>
                <tr className="text-left text-xs text-muted-foreground">
                  <th className="pb-2 font-medium">{t("col.closedAt")}</th>
                  <th className="pb-2 font-medium">{t("col.branch")}</th>
                  <th className="pb-2 font-medium">{t("col.closedBy")}</th>
                  <th className="pb-2 text-right font-medium">{t("col.cash")}</th>
                  <th className="pb-2 text-right font-medium">{t("col.card")}</th>
                  <th className="pb-2 text-right font-medium">{t("col.expected")}</th>
                  <th className="pb-2 text-right font-medium">{t("col.counted")}</th>
                  <th className="pb-2 text-right font-medium">{t("col.difference")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {history.sessions.map((s) => (
                  <tr
                    key={s.id}
                    className="cursor-pointer hover:bg-muted/50"
                    onClick={() => setSelected(s.id)}
                    data-testid="cash-history-row"
                  >
                    <td className="py-2">
                      <button
                        type="button"
                        className="text-left underline-offset-2 hover:underline"
                        onClick={(e) => {
                          e.stopPropagation();
                          setSelected(s.id);
                        }}
                      >
                        {when(s.closed_at)}
                      </button>
                    </td>
                    <td className="py-2">{s.branch_name}</td>
                    <td className="py-2">{s.closed_by ?? "—"}</td>
                    <td className="py-2 text-right tabular-nums">{money(s.cash_sales_minor)}</td>
                    <td className="py-2 text-right tabular-nums">{money(s.card_sales_minor)}</td>
                    <td className="py-2 text-right tabular-nums">{money(s.expected_minor)}</td>
                    <td className="py-2 text-right tabular-nums">{money(s.counted_minor ?? 0)}</td>
                    <td className="py-2 text-right">
                      <Diff minor={s.adjusted_difference_minor ?? 0} money={money} />
                      {s.corrections_count > 0 ? (
                        <span
                          className="block text-xs text-muted-foreground"
                          data-testid="cash-corrected"
                        >
                          {t("corrected", { amount: money(s.difference_minor ?? 0) })}
                        </span>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {history.truncated ? (
            <p className="text-xs text-muted-foreground">{t("truncated")}</p>
          ) : null}
        </>
      )}
      <CashDetailDialog
        slug={slug}
        sessionId={selected}
        onClose={() => setSelected(null)}
        onChanged={() => setReload((n) => n + 1)}
      />
    </section>
  );
}

function Fact({
  label,
  value,
  tone,
  testid,
}: {
  label: string;
  value: string;
  tone?: number;
  testid?: string;
}) {
  return (
    <div className="rounded-lg bg-muted/50 p-3">
      <p className="text-xs text-muted-foreground">{label}</p>
      <p
        className={cn(
          "mt-0.5 text-lg font-semibold tabular-nums",
          tone !== undefined && tone < 0 && "text-destructive",
          tone !== undefined && tone > 0 && "text-success",
        )}
        data-testid={testid}
      >
        {value}
      </p>
    </div>
  );
}

function Diff({ minor, money }: { minor: number; money: (m: number) => string }) {
  const t = useTranslations("reports.cashHistory");
  if (minor === 0) return <span className="text-muted-foreground tabular-nums">{t("exact")}</span>;
  return (
    <span
      className={cn(
        "inline-flex rounded-md px-2 py-0.5 text-xs font-medium tabular-nums",
        minor < 0 ? "bg-destructive/10 text-destructive" : "bg-success/10 text-success",
      )}
    >
      {minor < 0 ? t("short", { amount: money(-minor) }) : t("over", { amount: money(minor) })}
    </span>
  );
}

function CashDetailDialog({
  slug,
  sessionId,
  onClose,
  onChanged,
}: {
  slug: string;
  sessionId: string | null;
  onClose: () => void;
  onChanged: () => void;
}) {
  const t = useTranslations("reports.cashHistory");
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (sessionId && !dialog.open) dialog.showModal();
    if (!sessionId && dialog.open) dialog.close();
  }, [sessionId]);

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="m-auto w-[min(48rem,calc(100vw-2rem))] rounded-2xl border border-border bg-background p-0 text-foreground shadow-xl backdrop:bg-foreground/40"
      aria-label={t("detailTitle")}
      data-testid="cash-detail"
    >
      {sessionId ? (
        <div className="flex max-h-[90vh] flex-col gap-5 overflow-y-auto p-6">
          <div className="flex items-start justify-between gap-3">
            <h2 className="text-xl font-semibold">{t("detailTitle")}</h2>
            <button
              type="button"
              onClick={onClose}
              className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              aria-label={t("close")}
              data-testid="cash-detail-close"
            >
              <X className="size-5" aria-hidden="true" />
            </button>
          </div>
          <CashDetail key={sessionId} slug={slug} sessionId={sessionId} onChanged={onChanged} />
        </div>
      ) : null}
    </dialog>
  );
}

function CashDetail({
  slug,
  sessionId,
  onChanged,
}: {
  slug: string;
  sessionId: string;
  onChanged: () => void;
}) {
  const t = useTranslations("reports.cashHistory");
  const locale = useLocale();
  const { apiPrefix, me } = useSession();
  const canCorrect = me.permissions.includes("cash.correct");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, `/reports/cash-sessions/${encodeURIComponent(sessionId)}`)
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) return setFailed(true);
        const data = (await res.json()) as Detail;
        if (!cancelled) setDetail(data);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, sessionId]);

  if (failed)
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("loadError")}
      </p>
    );
  if (!detail) return null;
  const s = detail.session;
  const money = (minor: number) => formatMoney(minor, detail.currency, locale);
  const when = (iso: string | null) =>
    iso
      ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(
          new Date(iso),
        )
      : "—";
  const time = (iso: string) =>
    new Intl.DateTimeFormat(locale, { timeStyle: "short" }).format(new Date(iso));
  const line = (label: string, value: string, testid?: string) => (
    <div className="flex justify-between gap-3 py-1.5">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="text-right tabular-nums" data-testid={testid}>
        {value}
      </dd>
    </div>
  );

  return (
    <div className="flex flex-col gap-5 text-sm">
      <dl className="grid gap-x-8 sm:grid-cols-2">
        <div className="divide-y divide-border">
          {line(t("col.branch"), s.branch_name)}
          {line(t("col.openedAt"), when(s.opened_at))}
          {line(t("col.openedBy"), s.opened_by ?? "—")}
          {line(t("col.closedAt"), when(s.closed_at))}
          {line(t("col.closedBy"), s.closed_by ?? "—")}
        </div>
        <div className="divide-y divide-border">
          {line(t("col.float"), money(s.opening_float_minor))}
          {line(t("col.cash"), money(s.cash_sales_minor))}
          {line(t("col.card"), money(s.card_sales_minor))}
          {line(t("col.expected"), money(s.expected_minor), "detail-expected")}
          {line(t("col.counted"), money(s.counted_minor ?? 0))}
          <div className="flex justify-between gap-3 py-1.5">
            <dt className="text-muted-foreground">{t("col.difference")}</dt>
            <dd data-testid="detail-difference">
              <Diff minor={s.difference_minor ?? 0} money={money} />
            </dd>
          </div>
          {s.corrections_count > 0 ? (
            <div className="flex justify-between gap-3 py-1.5">
              <dt className="font-medium">{t("col.adjusted")}</dt>
              <dd data-testid="detail-adjusted">
                <Diff minor={s.adjusted_difference_minor ?? 0} money={money} />
              </dd>
            </div>
          ) : null}
        </div>
      </dl>
      {s.note ? (
        <p className="rounded-lg bg-muted/50 p-3">
          <span className="font-medium">{t("col.note")}: </span>
          {s.note}
        </p>
      ) : null}
      <Corrections
        corrections={detail.corrections}
        money={money}
        when={when}
        form={
          canCorrect ? (
            <CorrectionForm
              sessionId={sessionId}
              onSaved={(d) => {
                setDetail(d);
                onChanged();
              }}
            />
          ) : null
        }
      />
      <div>
        <h3 className="mb-2 font-semibold">{t("orders", { count: detail.orders.length })}</h3>
        {detail.orders.length === 0 ? (
          <p className="text-muted-foreground">{t("noOrders")}</p>
        ) : (
          <table className="w-full" data-testid="cash-detail-orders">
            <thead>
              <tr className="text-left text-xs text-muted-foreground">
                <th className="pb-2 font-medium">{t("col.order")}</th>
                <th className="pb-2 font-medium">{t("col.time")}</th>
                <th className="pb-2 text-right font-medium">{t("col.cash")}</th>
                <th className="pb-2 text-right font-medium">{t("col.card")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {detail.orders.map((o) => (
                <tr key={o.id}>
                  <td className="py-1.5">
                    <Link
                      href={`/t/${slug}/orders?id=${o.id}`}
                      className="font-medium underline-offset-2 hover:underline"
                    >
                      #{o.order_number}
                    </Link>
                  </td>
                  <td className="py-1.5">{time(o.paid_at)}</td>
                  <td className="py-1.5 text-right tabular-nums">
                    {o.cash_minor ? money(o.cash_minor) : "—"}
                  </td>
                  <td className="py-1.5 text-right tabular-nums">
                    {o.card_minor ? money(o.card_minor) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        <Lock className="size-3.5" aria-hidden="true" />
        {t("readOnly")}
      </p>
    </div>
  );
}

function Corrections({
  corrections,
  money,
  when,
  form,
}: {
  corrections: Correction[];
  money: (m: number) => string;
  when: (iso: string | null) => string;
  form: ReactNode;
}) {
  const t = useTranslations("reports.cashHistory");
  if (corrections.length === 0 && !form) return null;
  return (
    <div className="flex flex-col gap-3" data-testid="cash-corrections">
      <h3 className="font-semibold">{t("corrections.title")}</h3>
      {corrections.length === 0 ? (
        <p className="text-muted-foreground">{t("corrections.none")}</p>
      ) : (
        <ul className="divide-y divide-border rounded-lg border border-border">
          {corrections.map((c) => (
            <li key={c.id} className="flex items-start justify-between gap-3 p-3">
              <div>
                <p>{c.reason}</p>
                <p className="text-xs text-muted-foreground">
                  {c.created_by ?? "—"} · {when(c.created_at)}
                </p>
              </div>
              <span className="font-medium tabular-nums">
                {c.amount_minor > 0 ? "+" : ""}
                {money(c.amount_minor)}
              </span>
            </li>
          ))}
        </ul>
      )}
      {form}
    </div>
  );
}

function CorrectionForm({
  sessionId,
  onSaved,
}: {
  sessionId: string;
  onSaved: (d: Detail) => void;
}) {
  const t = useTranslations("reports.cashHistory.corrections");
  const { apiPrefix } = useSession();
  const [sign, setSign] = useState<1 | -1>(1);
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [attemptKey, setAttemptKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const box =
    "h-9 rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

  async function save(e: FormEvent) {
    e.preventDefault();
    const minor = parseToMinor(amount);
    if (minor === null || minor <= 0) return setError(t("errors.amount"));
    if (reason.trim().length < 3) return setError(t("errors.reason"));
    const key = attemptKey ?? newUuid();
    setAttemptKey(key);
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(
        apiPrefix,
        `/reports/cash-sessions/${encodeURIComponent(sessionId)}/corrections`,
        {
          method: "POST",
          headers: { "Idempotency-Key": key },
          body: JSON.stringify({ amount_minor: sign * minor, reason }),
        },
      );
      if (res.ok) {
        setAmount("");
        setReason("");
        setAttemptKey(null);
        onSaved((await res.json()) as Detail);
        return;
      }
      setAttemptKey(null);
      setError(t("errors.generic"));
    } catch {
      setError(t("errors.generic")); // keep the key: retrying is safe
    } finally {
      setBusy(false);
    }
  }

  return (
    <form
      onSubmit={save}
      className="flex flex-col gap-3 rounded-lg bg-muted/50 p-3"
      data-testid="correction-form"
    >
      <p className="text-xs text-muted-foreground">{t("help")}</p>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex rounded-lg bg-muted p-1" role="radiogroup" aria-label={t("kind")}>
          {([1, -1] as const).map((v) => (
            <button
              key={v}
              type="button"
              role="radio"
              aria-checked={sign === v}
              onClick={() => setSign(v)}
              className={cn(
                "rounded-md px-3 py-1",
                sign === v ? "bg-background font-medium shadow-sm" : "text-muted-foreground",
              )}
            >
              {v === 1 ? t("add") : t("subtract")}
            </button>
          ))}
        </div>
        <input
          className={cn(box, "w-28")}
          inputMode="decimal"
          placeholder="$0.00"
          aria-label={t("amount")}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          data-testid="correction-amount"
        />
        <input
          className={cn(box, "min-w-48 flex-1")}
          placeholder={t("reasonPlaceholder")}
          aria-label={t("reason")}
          maxLength={300}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          data-testid="correction-reason"
        />
        <Button type="submit" size="sm" disabled={busy} data-testid="correction-save">
          {t("save")}
        </Button>
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </form>
  );
}
