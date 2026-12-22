"use client";

import { Loader2, Minus, Plus, ShoppingBag, X } from "lucide-react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  createContext,
  type FormEvent,
  type ReactNode,
  useContext,
  useMemo,
  useState,
} from "react";

import { Button } from "@/components/ui/button";
import type { PublicMenu } from "@/lib/api";
import { formatMoney } from "@/lib/money";
import { cn } from "@/lib/utils";
import { newUuid } from "@/lib/uuid";

type Product = PublicMenu["categories"][number]["products"][number];
type Group = NonNullable<Product["modifier_groups"]>[number];
type Variant = NonNullable<Product["variants"]>[number];
type Option = Group["options"][number];
type Line = {
  key: string;
  product: Product;
  variant: Variant | null;
  options: Option[];
  note: string;
  quantity: number;
  unit_minor: number;
};
type Branch = { code: string; name: string };

type Cart = {
  lines: Line[];
  add: (line: Omit<Line, "key" | "quantity">) => void;
  open: () => void;
  choose: (p: Product) => void;
};

const CartContext = createContext<Cart | null>(null);
const inputClass =
  "h-10 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/**
 * Ordering from the menu: lines live in memory only (nothing stored on the
 * device); the API prices the order again and the customer pays at pickup.
 */
export function OrderProvider({
  slug,
  currency,
  branches,
  enabled,
  children,
}: {
  slug: string;
  currency: string;
  branches: Branch[];
  enabled: boolean;
  children: ReactNode;
}) {
  const [lines, setLines] = useState<Line[]>([]);
  const [sheet, setSheet] = useState(false);
  const [choosing, setChoosing] = useState<Product | null>(null);
  const locale = useLocale();
  const money = (m: number) => formatMoney(m, currency, locale);
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";

  const cart = useMemo<Cart>(
    () => ({
      lines,
      add: (line) =>
        setLines((prev) => {
          const key = [
            line.product.id,
            line.variant?.id ?? "",
            ...line.options.map((o) => o.id).sort(),
            line.note,
          ].join("|");
          const same = prev.find((l) => l.key === key);
          if (same)
            return prev.map((l) =>
              l.key === key ? { ...l, quantity: Math.min(99, l.quantity + 1) } : l,
            );
          return [...prev, { ...line, key, quantity: 1 }];
        }),
      open: () => setSheet(true),
      choose: (p) => setChoosing(p),
    }),
    [lines],
  );
  const count = lines.reduce((n, l) => n + l.quantity, 0);
  const total = lines.reduce((n, l) => n + l.unit_minor * l.quantity, 0);

  if (!enabled) return <>{children}</>;
  return (
    <CartContext.Provider value={cart}>
      {children}
      {count > 0 && !sheet ? (
        <div className="sticky bottom-4 z-30 mt-6 flex justify-center">
          <Button
            className="h-12 w-full max-w-md justify-between rounded-full shadow-lg"
            onClick={() => setSheet(true)}
            data-testid="cart-open"
          >
            <span className="flex items-center gap-2">
              <ShoppingBag className="size-4" aria-hidden="true" />
              <OrderText k="cart.view" values={{ count }} />
            </span>
            <span className="tabular-nums">{money(total)}</span>
          </Button>
        </div>
      ) : null}
      {choosing ? (
        <Chooser
          product={choosing}
          money={money}
          text={text}
          onCancel={() => setChoosing(null)}
          onAdd={(variant, options, note) => {
            const base = variant?.price_minor ?? choosing.price_minor;
            cart.add({
              product: choosing,
              variant,
              options,
              note,
              unit_minor: base + options.reduce((n, o) => n + o.price_delta_minor, 0),
            });
            setChoosing(null);
          }}
        />
      ) : null}
      {sheet ? (
        <Checkout
          slug={slug}
          branches={branches}
          lines={lines}
          setLines={setLines}
          money={money}
          text={text}
          onClose={() => setSheet(false)}
        />
      ) : null}
    </CartContext.Provider>
  );
}

function OrderText({ k, values }: { k: string; values?: Record<string, string | number> }) {
  const t = useTranslations("menu.order");
  return <>{t(k, values)}</>;
}

/** The "Agregar" button on one menu item. */
export function AddToOrder({ product }: { product: Product }) {
  const cart = useContext(CartContext);
  const t = useTranslations("menu.order");
  if (!cart) return null;
  const needsChoice =
    (product.variants?.length ?? 0) > 1 || (product.modifier_groups?.length ?? 0) > 0;
  return (
    <Button
      size="sm"
      variant="outline"
      className="mt-2"
      onClick={() =>
        needsChoice
          ? cart.choose(product)
          : cart.add({
              product,
              variant: product.variants?.[0] ?? null,
              options: [],
              note: "",
              unit_minor: product.variants?.[0]?.price_minor ?? product.price_minor,
            })
      }
      data-testid="menu-add"
    >
      <Plus className="size-4" aria-hidden="true" />
      {t("add")}
    </Button>
  );
}

function Chooser({
  product,
  money,
  text,
  onCancel,
  onAdd,
}: {
  product: Product;
  money: (m: number) => string;
  text: (v: Record<string, string>) => string;
  onCancel: () => void;
  onAdd: (variant: Variant | null, options: Option[], note: string) => void;
}) {
  const t = useTranslations("menu.order");
  const groups = product.modifier_groups ?? [];
  const variants = product.variants ?? [];
  const [variant, setVariant] = useState<Variant | null>(variants[0] ?? null);
  const [picked, setPicked] = useState<Record<string, string[]>>(() =>
    Object.fromEntries(
      groups.map((g) => [
        g.id,
        g.is_required && g.selection === "SINGLE" && g.options[0] ? [g.options[0].id] : [],
      ]),
    ),
  );
  const [note, setNote] = useState("");
  const chosen = groups.flatMap((g) => g.options.filter((o) => picked[g.id]?.includes(o.id)));
  const missing = groups.some((g) => g.is_required && !(picked[g.id]?.length ?? 0));
  const unit =
    (variant?.price_minor ?? product.price_minor) +
    chosen.reduce((n, o) => n + o.price_delta_minor, 0);

  function toggle(g: Group, id: string) {
    setPicked((prev) => {
      const cur = prev[g.id] ?? [];
      if (g.selection === "SINGLE")
        return { ...prev, [g.id]: cur.includes(id) && !g.is_required ? [] : [id] };
      if (cur.includes(id)) return { ...prev, [g.id]: cur.filter((x) => x !== id) };
      if (cur.length >= g.max_select) return prev;
      return { ...prev, [g.id]: [...cur, id] };
    });
  }

  const chip = (on: boolean) =>
    cn(
      "rounded-full border px-3 py-1.5 text-sm transition-colors",
      on ? "border-tenant-accent bg-tenant-accent/10 font-medium" : "border-border",
    );

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-foreground/40 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label={text(product.name)}
      data-testid="menu-chooser"
      onKeyDown={(e) => e.key === "Escape" && onCancel()}
    >
      <div className="flex max-h-[90dvh] w-full max-w-md flex-col gap-4 overflow-y-auto rounded-t-2xl bg-background p-5 shadow-lg sm:rounded-2xl">
        <div className="flex items-start justify-between gap-2">
          <p className="text-lg font-semibold">{text(product.name)}</p>
          <Button variant="ghost" size="icon" aria-label={t("close")} onClick={onCancel}>
            <X className="size-4" aria-hidden="true" />
          </Button>
        </div>
        {variants.length > 1 ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-semibold">{t("size")}</legend>
            <div className="flex flex-wrap gap-2">
              {variants.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  aria-pressed={variant?.id === v.id}
                  className={chip(variant?.id === v.id)}
                  onClick={() => setVariant(v)}
                >
                  {text(v.name)} · {money(v.price_minor)}
                </button>
              ))}
            </div>
          </fieldset>
        ) : null}
        {groups.map((g) => (
          <fieldset key={g.id} className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-semibold">
              {text(g.name)}{" "}
              <span className="text-xs font-normal text-muted-foreground">
                {g.is_required
                  ? t("required")
                  : g.selection === "MULTIPLE"
                    ? t("upTo", { max: g.max_select })
                    : t("optional")}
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
                    className={chip(on)}
                    onClick={() => toggle(g, o.id)}
                    data-testid="menu-option"
                  >
                    {text(o.name)}
                    {o.price_delta_minor > 0 ? ` +${money(o.price_delta_minor)}` : ""}
                  </button>
                );
              })}
            </div>
          </fieldset>
        ))}
        <label className="flex flex-col gap-1 text-sm font-semibold">
          {t("note")}
          <input
            className={inputClass}
            value={note}
            maxLength={140}
            placeholder={t("notePlaceholder")}
            onChange={(e) => setNote(e.target.value)}
          />
        </label>
        <Button
          className="h-11"
          disabled={missing}
          onClick={() => onAdd(variant, chosen, note.trim())}
          data-testid="menu-chooser-add"
        >
          {t("addFor", { price: money(unit) })}
        </Button>
      </div>
    </div>
  );
}

function pickupSlots(): Date[] {
  // Every 15 minutes from ~20 minutes from now, for the next 6 hours.
  const start = new Date(Date.now() + 20 * 60_000);
  start.setSeconds(0, 0);
  start.setMinutes(Math.ceil(start.getMinutes() / 15) * 15);
  return Array.from({ length: 24 }, (_, i) => new Date(start.getTime() + i * 15 * 60_000));
}

function Checkout({
  slug,
  branches,
  lines,
  setLines,
  money,
  text,
  onClose,
}: {
  slug: string;
  branches: Branch[];
  lines: Line[];
  setLines: (f: (prev: Line[]) => Line[]) => void;
  money: (m: number) => string;
  text: (v: Record<string, string>) => string;
  onClose: () => void;
}) {
  const t = useTranslations("menu.order");
  const locale = useLocale();
  const router = useRouter();
  const [branch, setBranch] = useState(branches[0]?.code ?? "");
  const [name, setName] = useState("");
  const [pickup, setPickup] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attemptKey, setAttemptKey] = useState<string | null>(null);
  const [slots] = useState(pickupSlots);
  const total = lines.reduce((n, l) => n + l.unit_minor * l.quantity, 0);
  const time = (d: Date) => new Intl.DateTimeFormat(locale, { timeStyle: "short" }).format(d);

  function step(key: string, delta: number) {
    setLines((prev) =>
      prev
        .map((l) => (l.key === key ? { ...l, quantity: Math.min(99, l.quantity + delta) } : l))
        .filter((l) => l.quantity > 0),
    );
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    const key = attemptKey ?? newUuid();
    setAttemptKey(key);
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`/api/v1/t/${slug}/public/orders`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": key },
        body: JSON.stringify({
          branch_code: branch,
          customer_label: name.trim(),
          notes: notes.trim() || null,
          pickup_at: pickup || null,
          items: lines.map((l) => ({
            product_id: l.product.id,
            quantity: l.quantity,
            variant_id: l.variant?.id ?? null,
            option_ids: l.options.map((o) => o.id),
            note: l.note || null,
          })),
        }),
      });
      if (res.ok) {
        const placed = (await res.json()) as { tracking_token: string };
        router.push(`/t/${slug}/pedido/${placed.tracking_token}`);
        return;
      }
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      const known = [
        "online.disabled",
        "online.busy",
        "online.pickup_invalid",
        "orders.product_unavailable",
      ];
      setError(
        known.includes(code) ? t(`errors.${code.replaceAll(".", "_")}`) : t("errors.generic"),
      );
      setAttemptKey(null);
    } catch {
      setError(t("errors.generic")); // keep the key: retrying is safe
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-foreground/40 sm:items-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label={t("title")}
      data-testid="checkout"
      onKeyDown={(e) => e.key === "Escape" && onClose()}
    >
      <form
        onSubmit={send}
        className="flex max-h-[92dvh] w-full max-w-md flex-col gap-4 overflow-y-auto rounded-t-2xl bg-background p-5 shadow-lg sm:rounded-2xl"
      >
        <div className="flex items-start justify-between gap-2">
          <h2 className="text-lg font-semibold">{t("title")}</h2>
          <Button
            type="button"
            variant="ghost"
            size="icon"
            aria-label={t("close")}
            onClick={onClose}
          >
            <X className="size-4" aria-hidden="true" />
          </Button>
        </div>
        {lines.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("empty")}</p>
        ) : (
          <ul className="divide-y divide-border" data-testid="checkout-lines">
            {lines.map((l) => (
              <li key={l.key} className="flex items-start gap-3 py-2 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">
                    {text(l.product.name)}
                    {l.variant && (l.product.variants?.length ?? 0) > 1
                      ? ` · ${text(l.variant.name)}`
                      : ""}
                  </p>
                  {l.options.length ? (
                    <p className="text-xs text-muted-foreground">
                      {l.options.map((o) => text(o.name)).join(", ")}
                    </p>
                  ) : null}
                  {l.note ? <p className="text-xs italic text-muted-foreground">{l.note}</p> : null}
                </div>
                <div className="flex items-center gap-1">
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-7"
                    aria-label={t("less")}
                    onClick={() => step(l.key, -1)}
                  >
                    <Minus className="size-3" aria-hidden="true" />
                  </Button>
                  <span className="w-6 text-center tabular-nums">{l.quantity}</span>
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    className="size-7"
                    aria-label={t("more")}
                    onClick={() => step(l.key, 1)}
                  >
                    <Plus className="size-3" aria-hidden="true" />
                  </Button>
                </div>
                <span className="w-20 text-right tabular-nums">
                  {money(l.unit_minor * l.quantity)}
                </span>
              </li>
            ))}
          </ul>
        )}
        {branches.length > 1 ? (
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("branch")}
            <select
              className={inputClass}
              value={branch}
              onChange={(e) => setBranch(e.target.value)}
              data-testid="checkout-branch"
            >
              {branches.map((b) => (
                <option key={b.code} value={b.code}>
                  {b.name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("name")}
          <input
            className={inputClass}
            value={name}
            maxLength={40}
            autoComplete="given-name"
            placeholder={t("namePlaceholder")}
            onChange={(e) => setName(e.target.value)}
            data-testid="checkout-name"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("pickup")}
          <select
            className={inputClass}
            value={pickup}
            onChange={(e) => setPickup(e.target.value)}
            data-testid="checkout-pickup"
          >
            <option value="">{t("asap")}</option>
            {slots.map((d) => (
              <option key={d.toISOString()} value={d.toISOString()}>
                {time(d)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("notes")}
          <input
            className={inputClass}
            value={notes}
            maxLength={300}
            onChange={(e) => setNotes(e.target.value)}
          />
        </label>
        <div className="flex items-center justify-between border-t border-border pt-3">
          <span className="font-semibold">{t("total")}</span>
          <span className="text-lg font-semibold tabular-nums" data-testid="checkout-total">
            {money(total)}
          </span>
        </div>
        <p className="-mt-2 text-xs text-muted-foreground">{t("payAtPickup")}</p>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <Button className="h-11" disabled={busy || lines.length === 0} data-testid="checkout-send">
          {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
          {t("send")}
        </Button>
      </form>
    </div>
  );
}
