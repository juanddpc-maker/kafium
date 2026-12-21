"use client";

import {
  AlertTriangle,
  ClipboardCheck,
  Loader2,
  PackageMinus,
  PackagePlus,
  Plus,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useSession } from "@/components/auth/session-gate";
import { BranchPicker, useBranch, type BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

type Supply = {
  id: string;
  name: string;
  unit: string;
  min_stock: string;
  stock: string;
  is_low: boolean;
  last_cost_minor: number | null;
  last_movement_at: string | null;
  version: number;
};
type StockView = { branch_code: string; currency: string; supplies: Supply[] };
type Movement = {
  id: string;
  supply_name: string;
  unit: string;
  kind: "RECEIPT" | "WASTE" | "COUNT";
  quantity_delta: string;
  counted_quantity: string | null;
  unit_cost_minor: number | null;
  reason: string | null;
  created_by: string | null;
  created_at: string;
};
type Kind = Movement["kind"];
type Notice = { tone: "ok" | "error"; text: string } | null;

const UNITS = ["g", "kg", "ml", "l", "pz"] as const;
const KNOWN_ERRORS = new Set([
  "inventory.not_found",
  "inventory.name_taken",
  "inventory.version_conflict",
  "inventory.not_enough",
  "inventory.reason_required",
  "inventory.quantity_invalid",
  "inventory.branch_invalid",
  "idempotency.key_reused",
  "auth.forbidden",
]);
const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** "12.5" / "12,5" → "12.5"; null when it isn't a non-negative number with ≤ 3 decimals. */
function parseQty(raw: string): string | null {
  const v = raw.trim().replace(",", ".");
  return /^\d{1,8}(\.\d{1,3})?$/.test(v) ? v : null;
}

export function StockManager({ slug, branches }: { slug: string; branches: BranchOption[] }) {
  const t = useTranslations("stock");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const canRead = me.permissions.includes("inventory.read");
  const canWrite = me.permissions.includes("inventory.write");
  const [branch, setBranch] = useBranch(slug, branches);
  const [view, setView] = useState<StockView | null>(null);
  const [moves, setMoves] = useState<Movement[]>([]);
  const [failed, setFailed] = useState(false);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);
  const [acting, setActing] = useState<{ id: string; kind: Kind } | null>(null);
  const [adding, setAdding] = useState(false);
  const [onlyLow, setOnlyLow] = useState(false);

  const fetchAll = useCallback(async (): Promise<[StockView, Movement[]] | null> => {
    if (!branch) return null;
    try {
      const q = `branch=${encodeURIComponent(branch)}`;
      const [a, b] = await Promise.all([
        authFetch(apiPrefix, `/inventory?${q}`),
        authFetch(apiPrefix, `/inventory/movements?${q}`),
      ]);
      if (!a.ok || !b.ok) return null;
      return [(await a.json()) as StockView, (await b.json()) as Movement[]];
    } catch {
      return null;
    }
  }, [apiPrefix, branch]);

  const apply = useCallback((r: [StockView, Movement[]] | null) => {
    if (r) {
      setView(r[0]);
      setMoves(r[1]);
    }
    setFailed(!r);
  }, []);

  useEffect(() => {
    if (!canRead) return;
    let cancelled = false;
    fetchAll().then((r) => {
      if (!cancelled) apply(r);
    });
    return () => {
      cancelled = true;
    };
  }, [fetchAll, apply, canRead]);

  const num = (v: string) =>
    new Intl.NumberFormat(locale, { maximumFractionDigits: 3 }).format(Number(v));
  const money = (minor: number) => formatMoney(minor, view?.currency ?? "MXN", locale);

  async function send(path: string, body: unknown, idempotent = false): Promise<boolean> {
    setBusy(true);
    setNotice(null);
    try {
      const res = await authFetch(apiPrefix, path, {
        method: "POST",
        headers: idempotent ? { "Idempotency-Key": newUuid() } : undefined,
        body: JSON.stringify(body),
      });
      if (res.ok) {
        setNotice({ tone: "ok", text: t("saved") });
        apply(await fetchAll());
        return true;
      }
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      setNotice({
        tone: "error",
        text: KNOWN_ERRORS.has(code)
          ? t(`errors.${code.replaceAll(".", "_")}`)
          : t("errors.generic"),
      });
      return false;
    } catch {
      setNotice({ tone: "error", text: t("errors.generic") });
      return false;
    } finally {
      setBusy(false);
    }
  }

  if (!canRead) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }

  const supplies = (view?.supplies ?? []).filter((s) => !onlyLow || s.is_low);
  const lowCount = (view?.supplies ?? []).filter((s) => s.is_low).length;

  return (
    <div className="flex flex-col gap-6" data-testid="stock-manager">
      <div className="flex flex-wrap items-center gap-3">
        <BranchPicker branches={branches} value={branch} onChange={setBranch} />
        {lowCount > 0 ? (
          <button
            type="button"
            onClick={() => setOnlyLow((v) => !v)}
            aria-pressed={onlyLow}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-sm",
              onlyLow ? "border-warning bg-warning/15" : "border-warning/40 text-warning",
            )}
            data-testid="stock-low-filter"
          >
            <AlertTriangle className="size-4" aria-hidden="true" />
            {t("lowCount", { count: lowCount })}
          </button>
        ) : null}
        {canWrite ? (
          <Button className="ml-auto" size="sm" disabled={busy} onClick={() => setAdding(true)}>
            <Plus className="size-4" aria-hidden="true" />
            {t("newSupply")}
          </Button>
        ) : null}
      </div>

      {notice ? (
        <p
          role={notice.tone === "error" ? "alert" : "status"}
          data-testid="stock-notice"
          className={
            notice.tone === "error"
              ? "rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
              : "rounded-lg border border-success/40 bg-success/10 p-3 text-sm text-success"
          }
        >
          {notice.text}
        </p>
      ) : null}

      {adding ? (
        <SupplyForm
          busy={busy}
          onCancel={() => setAdding(false)}
          onSubmit={async (body) => {
            if (await send("/inventory/supplies", body)) setAdding(false);
          }}
        />
      ) : null}

      {failed && !view ? (
        <p role="alert" className="text-sm text-destructive">
          {t("loadError")}
        </p>
      ) : !view ? (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          {t("loading")}
        </p>
      ) : view.supplies.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          {t("empty")}
        </p>
      ) : (
        <section className="overflow-hidden rounded-xl border border-border bg-background shadow-sm">
          <ul className="divide-y divide-border">
            {supplies.map((s) => (
              <li key={s.id} className="px-4 py-3" data-testid="supply-row">
                <div className="flex flex-wrap items-center gap-3">
                  <div className="min-w-0 flex-1">
                    <p className="flex items-center gap-2 font-medium">
                      {s.name}
                      {s.is_low ? (
                        <span className="inline-flex items-center gap-1 rounded-full bg-warning/15 px-2 py-0.5 text-[11px] font-medium text-warning">
                          <AlertTriangle className="size-3" aria-hidden="true" />
                          {t("low")}
                        </span>
                      ) : null}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {t("min", { qty: num(s.min_stock), unit: s.unit })}
                      {s.last_cost_minor !== null
                        ? ` · ${t("lastCost", { cost: money(s.last_cost_minor), unit: s.unit })}`
                        : ""}
                    </p>
                  </div>
                  <p
                    className={cn("text-lg font-semibold tabular-nums", s.is_low && "text-warning")}
                    data-testid="supply-stock"
                  >
                    {num(s.stock)}{" "}
                    <span className="text-sm font-normal text-muted-foreground">{s.unit}</span>
                  </p>
                  {canWrite ? (
                    <div className="flex flex-wrap gap-1">
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() => setActing({ id: s.id, kind: "RECEIPT" })}
                      >
                        <PackagePlus className="size-4" aria-hidden="true" />
                        {t("kinds.RECEIPT")}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => setActing({ id: s.id, kind: "WASTE" })}
                      >
                        <PackageMinus className="size-4" aria-hidden="true" />
                        {t("kinds.WASTE")}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={busy}
                        onClick={() => setActing({ id: s.id, kind: "COUNT" })}
                      >
                        <ClipboardCheck className="size-4" aria-hidden="true" />
                        {t("kinds.COUNT")}
                      </Button>
                    </div>
                  ) : null}
                </div>
                {acting?.id === s.id ? (
                  <MovementForm
                    kind={acting.kind}
                    supply={s}
                    busy={busy}
                    onCancel={() => setActing(null)}
                    onSubmit={async (body) => {
                      const ok = await send(
                        "/inventory/movements",
                        { branch_code: branch, supply_id: s.id, kind: acting.kind, ...body },
                        true,
                      );
                      if (ok) setActing(null);
                    }}
                  />
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      )}

      {moves.length > 0 ? (
        <section
          className="rounded-xl border border-border bg-background p-5 shadow-sm"
          data-testid="stock-history"
        >
          <h2 className="mb-3 text-sm font-semibold">{t("history")}</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-xs text-muted-foreground">
                  <th className="pb-2 font-medium">{t("when")}</th>
                  <th className="pb-2 font-medium">{t("supply")}</th>
                  <th className="pb-2 font-medium">{t("kind")}</th>
                  <th className="pb-2 text-right font-medium">{t("change")}</th>
                  <th className="pb-2 pl-4 font-medium">{t("detail")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {moves.map((m) => (
                  <tr key={m.id}>
                    <td className="py-1.5 whitespace-nowrap text-muted-foreground">
                      {new Intl.DateTimeFormat(locale, {
                        dateStyle: "short",
                        timeStyle: "short",
                      }).format(new Date(m.created_at))}
                    </td>
                    <td className="py-1.5">{m.supply_name}</td>
                    <td className="py-1.5">{t(`kinds.${m.kind}`)}</td>
                    <td
                      className={cn(
                        "py-1.5 text-right tabular-nums",
                        Number(m.quantity_delta) < 0 ? "text-destructive" : "text-success",
                      )}
                    >
                      {Number(m.quantity_delta) > 0 ? "+" : ""}
                      {num(m.quantity_delta)} {m.unit}
                    </td>
                    <td className="py-1.5 pl-4 text-muted-foreground">
                      {[
                        m.counted_quantity !== null
                          ? t("counted", { qty: num(m.counted_quantity), unit: m.unit })
                          : null,
                        m.unit_cost_minor !== null
                          ? t("lastCost", { cost: money(m.unit_cost_minor), unit: m.unit })
                          : null,
                        m.reason,
                        m.created_by,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
      <p className="text-xs text-muted-foreground">{t("note")}</p>
    </div>
  );
}

function SupplyForm({
  busy,
  onSubmit,
  onCancel,
}: {
  busy: boolean;
  onSubmit: (body: { name: string; unit: string; min_stock: string }) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("stock");
  const [name, setName] = useState("");
  const [unit, setUnit] = useState<string>("g");
  const [min, setMin] = useState("0");
  const [error, setError] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    const m = parseQty(min || "0");
    if (m === null) return setError(t("errors.qty"));
    setError(null);
    void onSubmit({ name: name.trim(), unit, min_stock: m });
  }

  return (
    <form
      onSubmit={submit}
      className="grid gap-3 rounded-xl border border-border bg-muted/30 p-4 sm:grid-cols-4"
      data-testid="supply-form"
    >
      <label className="flex flex-col gap-1 text-sm font-medium sm:col-span-2">
        {t("name")}
        <input
          className={inputClass}
          value={name}
          maxLength={80}
          placeholder={t("namePlaceholder")}
          onChange={(e) => setName(e.target.value)}
          autoFocus
        />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("unit")}
        <select className={inputClass} value={unit} onChange={(e) => setUnit(e.target.value)}>
          {UNITS.map((u) => (
            <option key={u} value={u}>
              {t(`units.${u}`)}
            </option>
          ))}
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("minStock")}
        <input
          className={inputClass}
          value={min}
          inputMode="decimal"
          onChange={(e) => setMin(e.target.value)}
        />
      </label>
      {error ? (
        <p role="alert" className="text-sm text-destructive sm:col-span-4">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 sm:col-span-4">
        <Button type="submit" size="sm" disabled={busy}>
          {t("create")}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

function MovementForm({
  kind,
  supply,
  busy,
  onSubmit,
  onCancel,
}: {
  kind: Kind;
  supply: Supply;
  busy: boolean;
  onSubmit: (body: {
    quantity: string;
    unit_cost_minor?: number | null;
    reason?: string | null;
  }) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("stock");
  const [qty, setQty] = useState("");
  const [cost, setCost] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    const q = parseQty(qty);
    if (q === null || (kind !== "COUNT" && Number(q) <= 0)) return setError(t("errors.qty"));
    let unitCost: number | null = null;
    if (kind === "RECEIPT" && cost.trim()) {
      unitCost = parseToMinor(cost);
      if (unitCost === null) return setError(t("errors.cost"));
    }
    if (kind === "WASTE" && !reason.trim()) return setError(t("errors.inventory_reason_required"));
    setError(null);
    void onSubmit({
      quantity: q,
      ...(kind === "RECEIPT" ? { unit_cost_minor: unitCost } : {}),
      reason: reason.trim() || null,
    });
  }

  return (
    <form
      onSubmit={submit}
      className="mt-3 flex flex-wrap items-end gap-2 rounded-lg bg-muted/30 p-3"
      data-testid="movement-form"
    >
      <label className="flex w-40 flex-col gap-1 text-sm font-medium">
        {t(`qtyLabel.${kind}`, { unit: supply.unit })}
        <input
          className={inputClass}
          value={qty}
          inputMode="decimal"
          onChange={(e) => setQty(e.target.value)}
          autoFocus
          data-testid="movement-qty"
        />
      </label>
      {kind === "RECEIPT" ? (
        <label className="flex w-40 flex-col gap-1 text-sm font-medium">
          {t("unitCost", { unit: supply.unit })}
          <input
            className={inputClass}
            value={cost}
            inputMode="decimal"
            placeholder="0.45"
            onChange={(e) => setCost(e.target.value)}
          />
        </label>
      ) : null}
      <label className="flex min-w-48 flex-1 flex-col gap-1 text-sm font-medium">
        {kind === "WASTE" ? t("reasonRequired") : t("reason")}
        <input
          className={inputClass}
          value={reason}
          maxLength={200}
          placeholder={t(`reasonPlaceholder.${kind}`)}
          onChange={(e) => setReason(e.target.value)}
          data-testid="movement-reason"
        />
      </label>
      <Button type="submit" size="sm" disabled={busy} data-testid="movement-save">
        {t("save")}
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
        {t("cancel")}
      </Button>
      {error ? (
        <p role="alert" className="w-full text-sm text-destructive">
          {error}
        </p>
      ) : null}
    </form>
  );
}
