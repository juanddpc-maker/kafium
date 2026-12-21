"use client";

import { CheckCircle2, Loader2, Minus, Plus, Trash2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { BranchPicker, useBranch, type BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

type Product = {
  id: string;
  name: Record<string, string>;
  price_minor: number;
  is_active: boolean;
  is_loyalty_eligible: boolean;
};
type ClubCustomer = {
  id: string;
  display_name: string;
  customer_code: string;
  balance_stamps: number;
};
type Rules = { is_active: boolean; stamps_required: number; reward: Record<string, string> };
type Catalog = {
  currency: string;
  categories: { id: string; name: Record<string, string>; products: Product[] }[];
};
type Line = { product: Product; quantity: number };
type Order = {
  number: number;
  total_minor: number;
  currency: string;
  payment: { method: string; change_minor: number } | null;
  customer: ClubCustomer | null;
  stamps_earned: number;
  reward_redeemed: boolean;
};

const POS_ERRORS = new Set([
  "orders.cash_insufficient",
  "orders.product_unavailable",
  "orders.branch_invalid",
  "orders.reference_invalid",
  "idempotency.key_reused",
  "auth.forbidden",
  "orders.customer_invalid",
  "loyalty.not_enough_stamps",
  "loyalty.no_eligible_item",
  "loyalty.inactive",
]);

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function PosTerminal({ slug, branches }: { slug: string; branches: BranchOption[] }) {
  const t = useTranslations("pos");
  const tc = useTranslations("posClub");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const canSell = me.permissions.includes("pos.access");
  const [branch, setBranch] = useBranch(slug, branches);
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [customer, setCustomer] = useState("");
  const [dineIn, setDineIn] = useState(false);
  const [method, setMethod] = useState<"CASH" | "CARD">("CASH");
  const [received, setReceived] = useState("");
  const [reference, setReference] = useState("");
  // One key per checkout attempt: a retry after a network error reuses it,
  // so the API never records the same sale twice.
  const [attemptKey, setAttemptKey] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState<Order | null>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [member, setMember] = useState<ClubCustomer | null>(null);
  const [redeem, setRedeem] = useState(false);
  const canClub = me.permissions.includes("customers.read");

  useEffect(() => {
    if (!canClub) return;
    let cancelled = false;
    authFetch(apiPrefix, "/loyalty/settings")
      .then(async (r) => {
        if (!cancelled && r.ok) setRules((await r.json()) as Rules);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, canClub]);

  const fetchCatalog = useCallback(async (): Promise<Catalog | null> => {
    try {
      const res = await authFetch(apiPrefix, "/catalog");
      return res.ok ? ((await res.json()) as Catalog) : null;
    } catch {
      return null;
    }
  }, [apiPrefix]);

  useEffect(() => {
    let cancelled = false;
    fetchCatalog().then((result) => {
      if (cancelled) return;
      if (result) setCatalog(result);
      setLoadFailed(!result);
    });
    return () => {
      cancelled = true;
    };
  }, [fetchCatalog]);

  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const currency = catalog?.currency ?? "MXN";
  const money = (minor: number) => formatMoney(minor, currency, locale);
  // Preview only: the API computes the real total from the catalog.
  const subtotal = useMemo(
    () => lines.reduce((sum, l) => sum + l.product.price_minor * l.quantity, 0),
    [lines],
  );
  const eligiblePrices = lines
    .filter((l) => l.product.is_loyalty_eligible)
    .map((l) => l.product.price_minor);
  const canRedeem = Boolean(
    member && rules?.is_active && member.balance_stamps >= rules.stamps_required,
  );
  const discount = redeem && canRedeem && eligiblePrices.length ? Math.max(...eligiblePrices) : 0;
  const total = subtotal - discount;
  const receivedMinor = received.trim() ? parseToMinor(received) : total;
  const change = receivedMinor !== null && receivedMinor >= total ? receivedMinor - total : null;

  function edit(next: Line[]) {
    setLines(next);
    setAttemptKey(null); // a different cart is a different sale
    setError(null);
  }

  function add(product: Product) {
    const found = lines.find((l) => l.product.id === product.id);
    edit(
      found
        ? lines.map((l) =>
            l.product.id === product.id ? { ...l, quantity: Math.min(99, l.quantity + 1) } : l,
          )
        : [...lines, { product, quantity: 1 }],
    );
  }

  function step(id: string, delta: number) {
    edit(
      lines
        .map((l) => (l.product.id === id ? { ...l, quantity: l.quantity + delta } : l))
        .filter((l) => l.quantity > 0),
    );
  }

  function reset() {
    setLines([]);
    setCustomer("");
    setDineIn(false);
    setMethod("CASH");
    setReceived("");
    setReference("");
    setAttemptKey(null);
    setError(null);
    setDone(null);
    setMember(null);
    setRedeem(false);
  }

  async function charge() {
    if (method === "CASH" && receivedMinor === null) return setError(t("errors.received"));
    const key = attemptKey ?? newUuid();
    setAttemptKey(key);
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(apiPrefix, "/pos/orders", {
        method: "POST",
        headers: { "Idempotency-Key": key },
        body: JSON.stringify({
          branch_code: branch,
          fulfillment_type: dineIn ? "DINE_IN" : "TAKEAWAY",
          customer_label: customer.trim() || null,
          items: lines.map((l) => ({ product_id: l.product.id, quantity: l.quantity })),
          payment:
            method === "CASH"
              ? { method, tendered_minor: receivedMinor }
              : { method, reference: reference.trim() || null },
          customer_id: member?.id ?? null,
          redeem_reward: redeem && canRedeem,
        }),
      });
      if (res.ok) {
        setDone((await res.json()) as Order);
        return;
      }
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      setError(
        POS_ERRORS.has(code) ? t(`errors.${code.replaceAll(".", "_")}`) : t("errors.generic"),
      );
      if (code === "orders.product_unavailable") {
        const fresh = await fetchCatalog();
        if (fresh) setCatalog(fresh);
      }
      if (code !== "") setAttemptKey(null); // refused: the next try is a new attempt
    } catch {
      setError(t("errors.generic")); // keep the key: retrying is safe
    } finally {
      setBusy(false);
    }
  }

  if (!canSell) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }

  if (done) {
    return (
      <div
        className="mx-auto flex max-w-md flex-col items-center gap-3 rounded-2xl border border-border bg-background p-8 text-center shadow-sm"
        data-testid="pos-done"
      >
        <CheckCircle2 className="size-12 text-success" aria-hidden="true" />
        <p className="text-2xl font-semibold" data-testid="pos-done-title">
          {t("done", { number: done.number })}
        </p>
        <p className="text-3xl font-semibold tabular-nums">
          {formatMoney(done.total_minor, done.currency, locale)}
        </p>
        {done.payment?.method === "CASH" ? (
          <p className="text-lg" data-testid="pos-done-change">
            {t("doneChange", {
              change: formatMoney(done.payment.change_minor, done.currency, locale),
            })}
          </p>
        ) : null}
        {done.customer ? (
          <p className="text-sm font-medium text-tenant-accent" data-testid="pos-done-stamps">
            {done.reward_redeemed ? `${tc("redeemed")} · ` : ""}
            {tc("earned", {
              name: done.customer.display_name,
              count: done.stamps_earned,
              balance: done.customer.balance_stamps,
            })}
          </p>
        ) : null}
        <p className="text-sm text-muted-foreground">{t("sentToKitchen")}</p>
        <Button className="mt-2 w-full" size="default" onClick={reset} autoFocus>
          {t("newSale")}
        </Button>
      </div>
    );
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
      <div className="flex flex-col gap-5">
        <BranchPicker branches={branches} value={branch} onChange={setBranch} />
        {!catalog ? (
          loadFailed ? (
            <p role="alert" className="text-sm text-destructive">
              {t("loadError")}
            </p>
          ) : (
            <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              {t("loading")}
            </p>
          )
        ) : catalog.categories.every((c) => c.products.every((p) => !p.is_active)) ? (
          <p className="text-sm text-muted-foreground">{t("noProducts")}</p>
        ) : (
          catalog.categories.map((c) => {
            const active = c.products.filter((p) => p.is_active);
            if (active.length === 0) return null;
            return (
              <section key={c.id} aria-label={text(c.name)}>
                <h2 className="mb-2 text-sm font-semibold text-muted-foreground">{text(c.name)}</h2>
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
                  {active.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => add(p)}
                      className="flex min-h-20 flex-col justify-between rounded-xl border border-border bg-background p-3 text-left shadow-sm transition-colors hover:border-tenant-accent hover:bg-tenant-accent/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                      data-testid="pos-product"
                    >
                      <span className="font-medium leading-tight">{text(p.name)}</span>
                      <span className="text-sm tabular-nums text-muted-foreground">
                        {money(p.price_minor)}
                      </span>
                    </button>
                  ))}
                </div>
              </section>
            );
          })
        )}
      </div>

      <aside
        className="flex flex-col gap-4 self-start rounded-2xl border border-border bg-background p-5 shadow-sm lg:sticky lg:top-20"
        aria-label={t("order")}
        data-testid="pos-cart"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold">{t("order")}</h2>
          {lines.length ? (
            <Button variant="ghost" size="sm" onClick={() => edit([])}>
              <Trash2 className="size-4" aria-hidden="true" />
              {t("clear")}
            </Button>
          ) : null}
        </div>

        {lines.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("empty")}</p>
        ) : (
          <ul className="divide-y divide-border">
            {lines.map((l) => (
              <li
                key={l.product.id}
                className="flex items-center gap-2 py-2"
                data-testid="pos-line"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{text(l.product.name)}</p>
                  <p className="text-xs tabular-nums text-muted-foreground">
                    {money(l.product.price_minor)}
                  </p>
                </div>
                <Button
                  variant="outline"
                  size="icon"
                  className="size-8"
                  aria-label={t("remove")}
                  onClick={() => step(l.product.id, -1)}
                >
                  <Minus className="size-4" aria-hidden="true" />
                </Button>
                <span className="w-6 text-center tabular-nums" data-testid="pos-qty">
                  {l.quantity}
                </span>
                <Button
                  variant="outline"
                  size="icon"
                  className="size-8"
                  aria-label={t("add")}
                  onClick={() => step(l.product.id, 1)}
                >
                  <Plus className="size-4" aria-hidden="true" />
                </Button>
                <span className="w-20 text-right text-sm font-medium tabular-nums">
                  {money(l.product.price_minor * l.quantity)}
                </span>
              </li>
            ))}
          </ul>
        )}

        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("customer")}
          <input
            className={inputClass}
            value={customer}
            maxLength={40}
            placeholder={t("customerPlaceholder")}
            onChange={(e) => setCustomer(e.target.value)}
          />
        </label>

        {canClub && rules?.is_active ? (
          <ClubPicker
            member={member}
            rules={rules}
            redeem={redeem}
            canRedeem={canRedeem}
            onPick={(c) => {
              setMember(c);
              setRedeem(false);
              if (c && !customer.trim()) setCustomer(c.display_name.split(" ")[0] ?? "");
              setAttemptKey(null);
            }}
            onRedeem={(v) => {
              setRedeem(v);
              setAttemptKey(null);
            }}
          />
        ) : null}

        <Segmented
          options={[
            { value: "TAKEAWAY", label: t("takeaway") },
            { value: "DINE_IN", label: t("dineIn") },
          ]}
          value={dineIn ? "DINE_IN" : "TAKEAWAY"}
          onChange={(v) => setDineIn(v === "DINE_IN")}
        />

        {discount ? (
          <p
            className="flex justify-between border-t border-border pt-3 text-sm"
            data-testid="pos-discount"
          >
            <span>{tc("discount")}</span>
            <span className="font-medium tabular-nums">−{money(discount)}</span>
          </p>
        ) : null}
        <div className="flex items-end justify-between border-t border-border pt-4">
          <div>
            <p className="text-sm text-muted-foreground">{t("total")}</p>
            <p className="text-xs text-muted-foreground">{t("taxIncluded")}</p>
          </div>
          <p className="text-3xl font-semibold tabular-nums" data-testid="pos-total">
            {money(total)}
          </p>
        </div>

        <Segmented
          options={[
            { value: "CASH", label: t("cash") },
            { value: "CARD", label: t("card") },
          ]}
          value={method}
          onChange={(v) => {
            setMethod(v as "CASH" | "CARD");
            setAttemptKey(null);
          }}
        />

        {method === "CASH" ? (
          <div className="flex flex-col gap-2">
            <label className="flex flex-col gap-1 text-sm font-medium">
              {t("received")}
              <input
                className={inputClass}
                inputMode="decimal"
                value={received}
                placeholder={money(total)}
                onChange={(e) => {
                  setReceived(e.target.value);
                  setAttemptKey(null);
                }}
              />
            </label>
            <div className="flex flex-wrap gap-1.5">
              {[null, 10000, 20000, 50000].map((amount) => (
                <Button
                  key={amount ?? "exact"}
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setReceived(amount === null ? "" : String(amount / 100));
                    setAttemptKey(null);
                  }}
                >
                  {amount === null ? t("exact") : money(amount)}
                </Button>
              ))}
            </div>
            <p className="flex justify-between text-sm">
              <span className="text-muted-foreground">{t("change")}</span>
              <span className="font-semibold tabular-nums" data-testid="pos-change">
                {change === null ? "—" : money(change)}
              </span>
            </p>
          </div>
        ) : (
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("reference")}
            <input
              className={inputClass}
              value={reference}
              maxLength={40}
              autoComplete="off"
              onChange={(e) => {
                setReference(e.target.value);
                setAttemptKey(null);
              }}
            />
            <span className="text-xs font-normal text-muted-foreground">{t("referenceHint")}</span>
          </label>
        )}

        {error ? (
          <p role="alert" className="text-sm text-destructive" data-testid="pos-error">
            {error}
          </p>
        ) : null}

        <Button
          className="h-12 text-base"
          disabled={
            busy ||
            lines.length === 0 ||
            !branch ||
            (method === "CASH" && change === null) ||
            (redeem && eligiblePrices.length === 0)
          }
          onClick={() => void charge()}
          data-testid="pos-charge"
        >
          {busy ? t("charging") : t("charge", { total: money(total) })}
        </Button>
        <p className="text-xs text-muted-foreground">{t("paymentNote")}</p>
      </aside>
    </div>
  );
}

function Segmented({
  options,
  value,
  onChange,
}: {
  options: { value: string; label: string }[];
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="grid grid-cols-2 gap-1 rounded-lg bg-muted p-1" role="radiogroup">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            "h-8 rounded-md text-sm font-medium transition-colors",
            value === o.value
              ? "bg-background text-foreground shadow-sm"
              : "text-muted-foreground hover:text-foreground",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function ClubPicker({
  member,
  rules,
  redeem,
  canRedeem,
  onPick,
  onRedeem,
}: {
  member: ClubCustomer | null;
  rules: Rules;
  redeem: boolean;
  canRedeem: boolean;
  onPick: (c: ClubCustomer | null) => void;
  onRedeem: (v: boolean) => void;
}) {
  const tc = useTranslations("posClub");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<ClubCustomer[] | null>(null);

  async function find() {
    if (!q.trim()) return;
    const res = await authFetch(apiPrefix, `/customers?q=${encodeURIComponent(q.trim())}`).catch(
      () => null,
    );
    const found = res?.ok ? ((await res.json()) as ClubCustomer[]) : [];
    // A scanned or typed card code is an exact match: pick it right away.
    if (found.length === 1) {
      onPick(found[0] ?? null);
      setResults(null);
      setQ("");
    } else setResults(found);
  }

  if (member) {
    return (
      <div
        className="rounded-xl border border-tenant-accent/40 bg-tenant-accent/5 p-3"
        data-testid="pos-member"
      >
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold">{member.display_name}</p>
            <p className="text-xs text-muted-foreground">
              {tc("stamps", { balance: member.balance_stamps, required: rules.stamps_required })}
            </p>
          </div>
          <Button variant="ghost" size="sm" onClick={() => onPick(null)}>
            {tc("change")}
          </Button>
        </div>
        {canRedeem ? (
          <label className="mt-2 flex items-start gap-2 text-sm">
            <input
              type="checkbox"
              checked={redeem}
              onChange={(e) => onRedeem(e.target.checked)}
              data-testid="pos-redeem"
            />
            <span>
              {tc("redeem", { reward: rules.reward[locale] ?? rules.reward["es-MX"] ?? "" })}
              <span className="block text-xs text-muted-foreground">{tc("redeemHint")}</span>
            </span>
          </label>
        ) : null}
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void find();
        }}
      >
        <input
          className={inputClass}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={tc("search")}
          aria-label={tc("title")}
          data-testid="pos-member-search"
        />
        <Button type="submit" variant="outline">
          {tc("find")}
        </Button>
      </form>
      {results && results.length === 0 ? (
        <p className="text-xs text-muted-foreground">{tc("noMatch")}</p>
      ) : null}
      {results && results.length > 1 ? (
        <ul className="max-h-40 divide-y divide-border overflow-y-auto rounded-lg border border-border">
          {results.map((c) => (
            <li key={c.id}>
              <button
                type="button"
                className="flex w-full justify-between px-3 py-2 text-left text-sm hover:bg-muted"
                onClick={() => {
                  onPick(c);
                  setResults(null);
                  setQ("");
                }}
              >
                <span className="truncate">{c.display_name}</span>
                <span className="font-mono text-xs text-muted-foreground">{c.customer_code}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
