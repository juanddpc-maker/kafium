"use client";

import {
  CheckCircle2,
  History,
  Loader2,
  Minus,
  NotebookPen,
  Plus,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { BranchPicker, useBranch, type BranchOption } from "@/components/orders/branch-picker";
import { Button } from "@/components/ui/button";
import { formatMoney, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

import { OnlineQueue } from "./online-queue";
import { newUuid } from "@/lib/uuid";

import { useHabitSentence } from "../customers/customer-habits";

type Product = {
  id: string;
  name: Record<string, string>;
  price_minor: number;
  is_active: boolean;
  is_loyalty_eligible: boolean;
  modifier_group_ids: string[];
  variants: Variant[];
};
type Variant = {
  id: string;
  name: Record<string, string>;
  price_minor: number;
  is_default: boolean;
};
type Option = {
  id: string;
  name: Record<string, string>;
  price_delta_minor: number;
  is_default: boolean;
  is_active: boolean;
};
type Group = {
  id: string;
  name: Record<string, string>;
  selection: "SINGLE" | "MULTIPLE";
  is_required: boolean;
  max_select: number;
  options: Option[];
};
type ClubCustomer = {
  id: string;
  display_name: string;
  customer_code: string;
  balance_stamps: number;
};
type RepeatLine = {
  product_id: string;
  name: Record<string, string>;
  variant_id: string | null;
  variant: Record<string, string> | null;
  quantity: number;
  option_ids: string[];
  options: Record<string, string>[];
  note: string | null;
  line_total_minor: number;
};
type Activity = {
  visits: number;
  spent_minor: number;
  avg_ticket_minor: number;
  last_visit_at: string | null;
  rewards_redeemed: number;
  last_reward_at: string | null;
  usual_weekday: number | null;
  usual_daypart: string | null;
  favourites: { product_id: string; name: Record<string, string>; quantity: number }[];
  recent: {
    id: string;
    number: number;
    placed_at: string;
    branch_name: string;
    total_minor: number;
    reward_redeemed: boolean;
    lines: RepeatLine[];
  }[];
};
type Rules = { is_active: boolean; stamps_required: number; reward: Record<string, string> };
type Catalog = {
  currency: string;
  categories: { id: string; name: Record<string, string>; products: Product[] }[];
  modifier_groups: Group[];
};
/** One cart line = a product with one set of options; key tells lines apart. */
type Line = {
  key: string;
  product: Product;
  variant: Variant | null;
  options: Option[];
  note: string;
  unit: number;
  quantity: number;
};
type Order = {
  id: string;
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
  "orders.option_invalid",
  "orders.option_too_many",
  "orders.option_required",
  "orders.variant_invalid",
]);

const QUICK_NOTES = ["noCinnamon", "noSugar", "extraHot", "lightIce"] as const;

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
  const [choosing, setChoosing] = useState<Product | null>(null);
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
  const subtotal = useMemo(() => lines.reduce((sum, l) => sum + l.unit * l.quantity, 0), [lines]);
  const eligiblePrices = lines.filter((l) => l.product.is_loyalty_eligible).map((l) => l.unit);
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

  /** Groups (with active options) that this product offers, in catalog order. */
  function groupsOf(product: Product): Group[] {
    return (catalog?.modifier_groups ?? [])
      .filter((g) => product.modifier_group_ids.includes(g.id))
      .map((g) => ({ ...g, options: g.options.filter((o) => o.is_active) }))
      .filter((g) => g.options.length > 0);
  }

  function tap(product: Product) {
    if (groupsOf(product).length > 0 || product.variants.length > 1) setChoosing(product);
    else add(product, product.variants[0] ?? null, [], "");
  }

  function add(product: Product, variant: Variant | null, options: Option[], note: string) {
    edit(withLine(lines, product, variant, options, note, 1));
  }

  /** Adds a past order's lines again, with today's prices; skips what is no longer sold. */
  function repeat(past: RepeatLine[]): number {
    const products = new Map(
      (catalog?.categories ?? []).flatMap((c) => c.products).map((p) => [p.id, p]),
    );
    const options = new Map(
      (catalog?.modifier_groups ?? []).flatMap((g) => g.options).map((o) => [o.id, o]),
    );
    let next = lines;
    let skipped = 0;
    for (const l of past) {
      const product = products.get(l.product_id);
      const chosen = l.option_ids.map((id) => options.get(id));
      // The same size if it's still sold; a product that now has no sizes sells as itself.
      const variant = l.variant_id
        ? (product?.variants.find((v) => v.id === l.variant_id) ?? null)
        : null;
      const sizeGone = product && product.variants.length > 0 && !variant;
      if (!product?.is_active || sizeGone || chosen.some((o) => !o?.is_active)) {
        skipped += 1;
        continue;
      }
      next = withLine(next, product, variant, chosen as Option[], l.note ?? "", l.quantity);
    }
    edit(next);
    return skipped;
  }

  function addFavourite(productId: string) {
    const product = (catalog?.categories ?? [])
      .flatMap((c) => c.products)
      .find((p) => p.id === productId && p.is_active);
    if (product) tap(product);
  }

  function setNote(key: string, note: string) {
    edit(lines.map((l) => (l.key === key ? { ...l, note: note.slice(0, 140) } : l)));
  }

  function step(key: string, delta: number) {
    edit(
      lines
        .map((l) => (l.key === key ? { ...l, quantity: Math.min(99, l.quantity + delta) } : l))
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
          items: lines.map((l) => ({
            product_id: l.product.id,
            variant_id: l.variant?.id ?? null,
            quantity: l.quantity,
            option_ids: l.options.map((o) => o.id),
            note: l.note.trim() || null,
          })),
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
        <Link
          href={`/t/${slug}/orders?id=${done.id}`}
          className="text-sm font-medium text-tenant-accent underline-offset-2 hover:underline"
          data-testid="pos-done-view"
        >
          {t("viewOrder")}
        </Link>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      {branch ? <OnlineQueue branch={branch} /> : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        {choosing ? (
          <OptionsChooser
            product={choosing}
            groups={groupsOf(choosing)}
            money={money}
            text={text}
            onCancel={() => setChoosing(null)}
            onAdd={(variant, options, note) => {
              add(choosing, variant, options, note);
              setChoosing(null);
            }}
          />
        ) : null}
        <div className="flex flex-col gap-5">
          <BranchPicker branches={branches} value={branch} onChange={setBranch} />
          {canClub && rules?.is_active ? (
            <ClubPicker
              member={member}
              rules={rules}
              money={money}
              text={text}
              onPick={(c) => {
                setMember(c);
                setRedeem(false);
                if (c && !customer.trim()) setCustomer(c.display_name.split(" ")[0] ?? "");
                setAttemptKey(null);
              }}
              onRepeat={repeat}
              onFavourite={addFavourite}
            />
          ) : null}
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
                  <h2 className="mb-2 text-sm font-semibold text-muted-foreground">
                    {text(c.name)}
                  </h2>
                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-4">
                    {active.map((p) => (
                      <button
                        key={p.id}
                        type="button"
                        onClick={() => tap(p)}
                        className="flex min-h-20 flex-col justify-between rounded-xl border border-border bg-background p-3 text-left shadow-sm transition-colors hover:border-tenant-accent hover:bg-tenant-accent/5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        data-testid="pos-product"
                      >
                        <span className="font-medium leading-tight">{text(p.name)}</span>
                        <span className="text-sm tabular-nums text-muted-foreground">
                          {p.variants.length > 1
                            ? t("options.from", {
                                price: money(Math.min(...p.variants.map((v) => v.price_minor))),
                              })
                            : money(p.variants[0]?.price_minor ?? p.price_minor)}
                          {p.modifier_group_ids.length > 0 || p.variants.length > 1 ? (
                            <span className="ml-1 text-xs">· {t("options.has")}</span>
                          ) : null}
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
                <li key={l.key} className="flex items-center gap-2 py-2" data-testid="pos-line">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium">{text(l.product.name)}</p>
                    {l.variant || l.options.length > 0 ? (
                      <p className="text-xs text-muted-foreground" data-testid="pos-line-options">
                        {[l.variant, ...l.options]
                          .filter((x) => x !== null)
                          .map((x) => text(x.name))
                          .join(", ")}
                      </p>
                    ) : null}
                    <p className="text-xs tabular-nums text-muted-foreground">{money(l.unit)}</p>
                    <LineNote note={l.note} onChange={(v) => setNote(l.key, v)} />
                  </div>
                  <Button
                    variant="outline"
                    size="icon"
                    className="size-8"
                    aria-label={t("remove")}
                    onClick={() => step(l.key, -1)}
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
                    onClick={() => step(l.key, 1)}
                  >
                    <Plus className="size-4" aria-hidden="true" />
                  </Button>
                  <span className="w-20 text-right text-sm font-medium tabular-nums">
                    {money(l.unit * l.quantity)}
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

          {member && canRedeem && rules ? (
            <label className="flex items-start gap-2 rounded-xl border border-tenant-accent/40 bg-tenant-accent/5 p-3 text-sm">
              <input
                type="checkbox"
                checked={redeem}
                onChange={(e) => {
                  setRedeem(e.target.checked);
                  setAttemptKey(null);
                }}
                data-testid="pos-redeem"
              />
              <span>
                {tc("redeem", { reward: text(rules.reward) })}
                <span className="block text-xs text-muted-foreground">{tc("redeemHint")}</span>
              </span>
            </label>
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
              <span className="text-xs font-normal text-muted-foreground">
                {t("referenceHint")}
              </span>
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
  money,
  text,
  onPick,
  onRepeat,
  onFavourite,
}: {
  member: ClubCustomer | null;
  rules: Rules;
  money: (minor: number) => string;
  text: (v: Record<string, string>) => string;
  onPick: (c: ClubCustomer | null) => void;
  onRepeat: (lines: RepeatLine[]) => number;
  onFavourite: (productId: string) => void;
}) {
  const tc = useTranslations("posClub");
  const { apiPrefix } = useSession();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<ClubCustomer[] | null>(null);

  // Suggest matches while typing (code, name, last name or phone).
  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) return;
    let cancelled = false;
    const timer = setTimeout(() => {
      authFetch(apiPrefix, `/customers?q=${encodeURIComponent(term)}`)
        .then(async (res) => {
          const found = res.ok ? ((await res.json()) as ClubCustomer[]) : [];
          if (!cancelled) setResults(found.slice(0, 8));
        })
        .catch(() => undefined);
    }, 250);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [q, apiPrefix]);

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
      <CustomerPanel
        member={member}
        rules={rules}
        money={money}
        text={text}
        onClose={() => onPick(null)}
        onRepeat={onRepeat}
        onFavourite={onFavourite}
      />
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
          onChange={(e) => {
            setQ(e.target.value);
            if (e.target.value.trim().length < 2) setResults(null);
          }}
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
      {results && results.length > 0 ? (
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
                <span className="flex items-center gap-2 text-xs text-muted-foreground">
                  <span className="font-mono">{c.customer_code}</span>
                  <span>{tc("stampsShort", { count: c.balance_stamps })}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

/** Picks size/milk/extras for one product. Defaults start selected. */
function OptionsChooser({
  product,
  groups,
  money,
  text,
  onCancel,
  onAdd,
}: {
  product: Product;
  groups: Group[];
  money: (minor: number) => string;
  text: (v: Record<string, string>) => string;
  onCancel: () => void;
  onAdd: (variant: Variant | null, options: Option[], note: string) => void;
}) {
  const t = useTranslations("pos");
  const [note, setNoteText] = useState("");
  const [variant, setVariant] = useState<Variant | null>(
    () => product.variants.find((v) => v.is_default) ?? product.variants[0] ?? null,
  );
  const [picked, setPicked] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(
      groups.map((g) => [g.id, g.options.filter((o) => o.is_default).map((o) => o.id)]),
    ),
  );
  const chosen = groups.flatMap((g) => g.options.filter((o) => picked[g.id]?.includes(o.id)));
  const missing = groups.filter((g) => g.is_required && !(picked[g.id]?.length ?? 0));
  const base = variant?.price_minor ?? product.price_minor;
  const unit = base + chosen.reduce((sum, o) => sum + o.price_delta_minor, 0);

  function toggle(g: Group, optionId: string) {
    setPicked((prev) => {
      const current = prev[g.id] ?? [];
      if (g.selection === "SINGLE") {
        const next = current.includes(optionId) && !g.is_required ? [] : [optionId];
        return { ...prev, [g.id]: next };
      }
      if (current.includes(optionId))
        return { ...prev, [g.id]: current.filter((id) => id !== optionId) };
      if (current.length >= g.max_select) return prev;
      return { ...prev, [g.id]: [...current, optionId] };
    });
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-foreground/40 p-4 sm:items-center"
      role="dialog"
      aria-modal="true"
      aria-label={text(product.name)}
      data-testid="pos-options"
      onKeyDown={(e) => {
        if (e.key === "Escape") onCancel();
      }}
    >
      <div className="flex max-h-full w-full max-w-md flex-col gap-4 overflow-y-auto rounded-2xl bg-background p-5 shadow-lg">
        <div className="flex items-start justify-between gap-2">
          <div>
            <p className="text-lg font-semibold">{text(product.name)}</p>
            <p className="text-sm text-muted-foreground">{money(base)}</p>
          </div>
          <Button variant="ghost" size="icon" aria-label={t("options.close")} onClick={onCancel}>
            <X className="size-4" aria-hidden="true" />
          </Button>
        </div>
        {product.variants.length > 1 ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-semibold">{t("options.size")}</legend>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
              {product.variants.map((v) => {
                const on = variant?.id === v.id;
                return (
                  <button
                    key={v.id}
                    type="button"
                    aria-pressed={on}
                    onClick={() => setVariant(v)}
                    className={cn(
                      "flex flex-col items-start rounded-xl border px-3 py-2 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      on
                        ? "border-tenant-accent bg-tenant-accent/10"
                        : "border-border hover:border-tenant-accent",
                    )}
                    data-testid="pos-size"
                  >
                    <span className="text-sm font-medium">{text(v.name)}</span>
                    <span className="text-sm tabular-nums text-muted-foreground">
                      {money(v.price_minor)}
                    </span>
                  </button>
                );
              })}
            </div>
          </fieldset>
        ) : null}
        {groups.map((g) => (
          <fieldset key={g.id} className="flex flex-col gap-2">
            <legend className="mb-1 flex items-center gap-2 text-sm font-semibold">
              {text(g.name)}
              <span className="text-xs font-normal text-muted-foreground">
                {g.is_required
                  ? t("options.required")
                  : g.selection === "MULTIPLE"
                    ? t("options.upTo", { max: g.max_select })
                    : t("options.optional")}
              </span>
            </legend>
            <div className="flex flex-wrap gap-2">
              {g.options.map((o) => {
                const on = picked[g.id]?.includes(o.id) ?? false;
                return (
                  <button
                    key={o.id}
                    type="button"
                    aria-pressed={on}
                    onClick={() => toggle(g, o.id)}
                    className={cn(
                      "rounded-full border px-3 py-1.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                      on
                        ? "border-tenant-accent bg-tenant-accent/10 font-medium"
                        : "border-border hover:border-tenant-accent",
                    )}
                    data-testid="pos-option"
                  >
                    {text(o.name)}
                    {o.price_delta_minor > 0 ? (
                      <span className="ml-1 tabular-nums text-muted-foreground">
                        +{money(o.price_delta_minor)}
                      </span>
                    ) : null}
                  </button>
                );
              })}
            </div>
          </fieldset>
        ))}
        <label className="flex flex-col gap-1 text-sm font-semibold">
          {t("note.label")}
          <input
            className={inputClass}
            value={note}
            maxLength={140}
            placeholder={t("note.placeholder")}
            onChange={(e) => setNoteText(e.target.value)}
            data-testid="pos-options-note"
          />
        </label>
        <div className="-mt-2 flex flex-wrap gap-1.5">
          {QUICK_NOTES.map((k) => {
            const label = t(`note.quick.${k}`);
            return (
              <button
                key={k}
                type="button"
                className="rounded-full border border-border px-2.5 py-1 text-xs hover:border-tenant-accent"
                onClick={() =>
                  setNoteText((prev) =>
                    prev.includes(label)
                      ? prev
                      : (prev ? `${prev}, ${label}` : label).slice(0, 140),
                  )
                }
              >
                {label}
              </button>
            );
          })}
        </div>
        <Button
          className="w-full"
          disabled={missing.length > 0}
          onClick={() => onAdd(variant, chosen, note)}
          data-testid="pos-options-add"
          autoFocus
        >
          {t("options.add", { price: money(unit) })}
        </Button>
      </div>
    </div>
  );
}

/** A short note for the barista on one cart line, e.g. "sin canela". */
function LineNote({ note, onChange }: { note: string; onChange: (v: string) => void }) {
  const t = useTranslations("pos");
  const [open, setOpen] = useState(false);
  if (!open && !note) {
    return (
      <button
        type="button"
        className="mt-0.5 inline-flex items-center gap-1 text-xs text-tenant-accent hover:underline"
        onClick={() => setOpen(true)}
        data-testid="pos-line-add-note"
      >
        <NotebookPen className="size-3" aria-hidden="true" />
        {t("note.add")}
      </button>
    );
  }
  return (
    <input
      className="mt-1 h-7 w-full rounded-md border border-border bg-background px-2 text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      value={note}
      maxLength={140}
      placeholder={t("note.placeholder")}
      aria-label={t("note.label")}
      autoFocus={open && !note}
      onChange={(e) => onChange(e.target.value)}
      onBlur={() => setOpen(false)}
      data-testid="pos-line-note"
    />
  );
}

/** Adds `quantity` of one product+options+note, merging with an identical line. */
function withLine(
  lines: Line[],
  product: Product,
  variant: Variant | null,
  options: Option[],
  note: string,
  quantity: number,
): Line[] {
  const clean = note.trim();
  const key = [product.id, variant?.id ?? "", ...options.map((o) => o.id).sort(), clean].join("|");
  const base = variant?.price_minor ?? product.price_minor;
  const unit = base + options.reduce((sum, o) => sum + o.price_delta_minor, 0);
  return lines.some((l) => l.key === key)
    ? lines.map((l) =>
        l.key === key ? { ...l, quantity: Math.min(99, l.quantity + quantity) } : l,
      )
    : [
        ...lines,
        { key, product, variant, options, note: clean, unit, quantity: Math.min(99, quantity) },
      ];
}

/** The chosen customer: stamps, totals, favourites and last orders to repeat. */
function CustomerPanel({
  member,
  rules,
  money,
  text,
  onClose,
  onRepeat,
  onFavourite,
}: {
  member: ClubCustomer;
  rules: Rules;
  money: (minor: number) => string;
  text: (v: Record<string, string>) => string;
  onClose: () => void;
  onRepeat: (lines: RepeatLine[]) => number;
  onFavourite: (productId: string) => void;
}) {
  const tc = useTranslations("posClub");
  const locale = useLocale();
  const { apiPrefix } = useSession();
  const { slug } = useParams<{ slug: string }>();
  const habit = useHabitSentence();
  const [activity, setActivity] = useState<Activity | null>(null);
  const [failed, setFailed] = useState(false);
  const [skipped, setSkipped] = useState(0);

  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, `/pos/customers/${member.id}/activity`)
      .then(async (res) => {
        if (cancelled) return;
        if (res.ok) setActivity((await res.json()) as Activity);
        else setFailed(true);
      })
      .catch(() => {
        if (!cancelled) setFailed(true);
      });
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, member.id]);

  const date = (iso: string) =>
    new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(iso));
  const required = rules.stamps_required;
  const filled = Math.min(member.balance_stamps, required);

  return (
    <section
      className="flex flex-col gap-4 rounded-2xl border border-tenant-accent/40 bg-tenant-accent/5 p-4"
      aria-label={member.display_name}
      data-testid="pos-member"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-lg font-semibold">{member.display_name}</p>
          <p className="font-mono text-xs text-muted-foreground">{member.customer_code}</p>
        </div>
        <Button variant="outline" size="sm" onClick={onClose}>
          {tc("change")}
        </Button>
      </div>

      <div>
        <p className="mb-1.5 text-sm font-medium">
          {tc("stamps", { balance: member.balance_stamps, required })}
        </p>
        <div className="flex flex-wrap gap-1" aria-hidden="true">
          {Array.from({ length: required }, (_, i) => (
            <span
              key={i}
              className={cn(
                "size-4 rounded-full border",
                i < filled
                  ? "border-tenant-primary bg-tenant-primary"
                  : "border-border bg-background",
              )}
            />
          ))}
        </div>
      </div>

      {failed ? (
        <p role="alert" className="text-sm text-destructive">
          {tc("activityError")}
        </p>
      ) : !activity ? (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" aria-hidden="true" />
          {tc("activityLoading")}
        </p>
      ) : (
        <>
          <dl className="grid grid-cols-2 gap-2 sm:grid-cols-5" data-testid="pos-member-stats">
            {[
              [tc("visits"), String(activity.visits)],
              [tc("spent"), money(activity.spent_minor)],
              [tc("avgTicket"), money(activity.avg_ticket_minor)],
              [tc("lastVisit"), activity.last_visit_at ? date(activity.last_visit_at) : "—"],
              [
                tc("rewardsRedeemed"),
                String(activity.rewards_redeemed),
                activity.last_reward_at
                  ? tc("lastReward", { date: date(activity.last_reward_at) })
                  : undefined,
              ],
            ].map(([label, value, hint]) => (
              <div key={label} className="rounded-lg bg-background px-3 py-2" title={hint}>
                <dt className="text-xs text-muted-foreground">{label}</dt>
                <dd className="font-semibold tabular-nums">{value}</dd>
              </div>
            ))}
          </dl>
          {habit(activity.usual_weekday, activity.usual_daypart) ? (
            <p className="text-sm text-muted-foreground" data-testid="pos-member-habit">
              {habit(activity.usual_weekday, activity.usual_daypart)}
            </p>
          ) : null}

          {activity.favourites.length > 0 ? (
            <div>
              <p className="mb-1.5 text-xs font-medium text-muted-foreground">{tc("favourites")}</p>
              <div className="flex flex-wrap gap-2">
                {activity.favourites.map((f) => (
                  <button
                    key={f.product_id}
                    type="button"
                    onClick={() => onFavourite(f.product_id)}
                    className="rounded-full border border-border bg-background px-3 py-1 text-sm hover:border-tenant-accent"
                    data-testid="pos-favourite"
                  >
                    {text(f.name)} <span className="text-muted-foreground">×{f.quantity}</span>
                  </button>
                ))}
              </div>
            </div>
          ) : null}

          <div>
            <p className="mb-1.5 flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
              <History className="size-3.5" aria-hidden="true" />
              {tc("recent")}
            </p>
            {activity.recent.length === 0 ? (
              <p className="text-sm text-muted-foreground">{tc("noOrders")}</p>
            ) : (
              <ul className="flex flex-col gap-2">
                {activity.recent.map((o) => (
                  <li
                    key={o.id}
                    className="flex items-center gap-3 rounded-lg bg-background px-3 py-2"
                    data-testid="pos-recent-order"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="text-xs text-muted-foreground">
                        {date(o.placed_at)} ·{" "}
                        <Link
                          href={`/t/${slug}/orders?id=${o.id}`}
                          className="underline-offset-2 hover:text-foreground hover:underline"
                          aria-label={tc("viewOrder")}
                          title={tc("viewOrder")}
                          data-testid="pos-recent-view"
                        >
                          #{o.number}
                        </Link>{" "}
                        · {money(o.total_minor)}
                      </p>
                      <p className="truncate text-sm">
                        {o.lines
                          .map(
                            (l) =>
                              `${l.quantity}× ${text(l.name)}` +
                              (l.variant ? ` ${text(l.variant)}` : "") +
                              (l.options.length
                                ? ` (${l.options.map((x) => text(x)).join(", ")})`
                                : "") +
                              (l.note ? ` · ${l.note}` : ""),
                          )
                          .join(" + ")}
                      </p>
                    </div>
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setSkipped(onRepeat(o.lines))}
                      data-testid="pos-repeat"
                    >
                      <RotateCcw className="size-4" aria-hidden="true" />
                      {tc("repeat")}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {skipped > 0 ? (
              <p role="status" className="mt-2 text-xs text-warning">
                {tc("repeatSkipped", { count: skipped })}
              </p>
            ) : null}
          </div>
        </>
      )}
    </section>
  );
}
