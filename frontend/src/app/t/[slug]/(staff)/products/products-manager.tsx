"use client";

import { Archive, Loader2, Pencil, Plus, Stamp } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { formatMoney, minorToInput, parseToMinor } from "@/lib/money";
import { authFetch } from "@/lib/session";

import { ModifiersManager, type ModifierGroup } from "./modifiers-manager";

type Product = {
  id: string;
  category_id: string;
  name: Record<string, string>;
  description: Record<string, string>;
  price_minor: number;
  sku: string | null;
  is_active: boolean;
  is_loyalty_eligible: boolean;
  display_order: number;
  version: number;
  modifier_group_ids: string[];
  variants: Variant[];
};
type Variant = {
  id: string;
  name: Record<string, string>;
  price_minor: number;
  is_default: boolean;
};
/** What the form sends for the product's sizes (empty = sold as itself). */
type VariantBody = { id?: string; name: Record<string, string>; price_minor: number };
type Category = {
  id: string;
  name: Record<string, string>;
  display_order: number;
  is_active: boolean;
  version: number;
  products: Product[];
};
type Catalog = { currency: string; categories: Category[]; modifier_groups: ModifierGroup[] };

type Editing =
  | { kind: "product"; categoryId: string; product?: Product }
  | { kind: "category"; category?: Category };

type Notice = { tone: "ok" | "error"; text: string } | null;

const KNOWN_ERRORS = new Set([
  "catalog.version_conflict",
  "catalog.not_found",
  "catalog.category_not_empty",
  "catalog.category_invalid",
  "catalog.sku_taken",
  "catalog.group_invalid",
  "catalog.variant_invalid",
  "auth.forbidden",
]);

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function ProductsManager() {
  const t = useTranslations("products");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const canWrite = me.permissions.includes("catalog.write");
  const [catalog, setCatalog] = useState<Catalog | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);

  const fetchCatalog = useCallback(async (): Promise<Catalog | null> => {
    try {
      const res = await authFetch(apiPrefix, "/catalog");
      return res.ok ? ((await res.json()) as Catalog) : null;
    } catch {
      return null;
    }
  }, [apiPrefix]);

  const load = useCallback(async () => {
    const result = await fetchCatalog();
    if (result) setCatalog(result);
    setLoadFailed(!result);
  }, [fetchCatalog]);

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

  /**
   * Sends a write; on success reloads and returns the response body ({} when empty),
   * on failure shows the API's error code and returns null.
   */
  async function write(
    path: string,
    method: "POST" | "PATCH" | "PUT",
    body?: unknown,
  ): Promise<{ id?: string } | null> {
    setBusy(true);
    setNotice(null);
    try {
      const res = await authFetch(apiPrefix, path, {
        method,
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (res.ok) {
        const data = (await res.json().catch(() => ({}))) as { id?: string };
        setNotice({ tone: "ok", text: t("saved") });
        await load();
        return data ?? {};
      }
      const problem = (await res.json().catch(() => null)) as { code?: string } | null;
      const code = problem?.code ?? "";
      setNotice({
        tone: "error",
        text: KNOWN_ERRORS.has(code)
          ? t(`errors.${code.replaceAll(".", "_")}`)
          : t("errors.generic"),
      });
      if (code === "catalog.version_conflict" || code === "catalog.not_found") await load();
      return null;
    } catch {
      setNotice({ tone: "error", text: t("errors.generic") });
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function archive(kind: "categories" | "products", id: string) {
    setConfirming(null);
    await write(`/catalog/${kind}/${id}/archive`, "POST");
  }

  if (loadFailed && !catalog) {
    return (
      <div role="alert" className="flex items-center gap-3 text-sm text-destructive">
        {t("loadError")}
        <Button variant="outline" size="sm" onClick={() => void load()}>
          {t("retry")}
        </Button>
      </div>
    );
  }
  if (!catalog) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        {t("loading")}
      </p>
    );
  }

  // Size names already used in this cafeteria ("12 oz", "16 oz"), offered on every product.
  const sizeNames: string[] = [];
  for (const c of catalog.categories)
    for (const p of c.products)
      for (const v of p.variants) {
        const n = v.name["es-MX"] ?? "";
        if (n && !sizeNames.some((x) => x.toLowerCase() === n.toLowerCase())) sizeNames.push(n);
      }

  const ArchiveControl = ({ kind, id }: { kind: "categories" | "products"; id: string }) =>
    confirming === id ? (
      <span className="flex items-center gap-1">
        <span className="text-xs text-muted-foreground">{t("confirmArchive")}</span>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void archive(kind, id)}>
          {t("yes")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirming(null)}>
          {t("cancel")}
        </Button>
      </span>
    ) : (
      <Button size="sm" variant="ghost" onClick={() => setConfirming(id)} disabled={busy}>
        <Archive className="size-4" aria-hidden="true" />
        {t("archive")}
      </Button>
    );

  return (
    <div className="flex flex-col gap-6" data-testid="products-manager">
      {!canWrite ? (
        <p
          className="rounded-xl border border-border bg-muted/50 p-4 text-sm"
          data-testid="read-only"
        >
          {t("readOnly")}
        </p>
      ) : null}

      {notice ? (
        <p
          role={notice.tone === "error" ? "alert" : "status"}
          data-testid="catalog-notice"
          className={
            notice.tone === "error"
              ? "rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
              : "rounded-lg border border-success/40 bg-success/10 p-3 text-sm text-success"
          }
        >
          {notice.text}
        </p>
      ) : null}

      {canWrite ? (
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => setEditing({ kind: "category" })} disabled={busy}>
            <Plus className="size-4" aria-hidden="true" />
            {t("newCategory")}
          </Button>
        </div>
      ) : null}

      {editing?.kind === "category" && !editing.category ? (
        <CategoryForm
          busy={busy}
          onCancel={() => setEditing(null)}
          onSubmit={async (name) => {
            if (await write("/catalog/categories", "POST", { name: { "es-MX": name } }))
              setEditing(null);
          }}
        />
      ) : null}

      {catalog.categories.length === 0 ? (
        <p className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          {t("emptyCatalog")}
        </p>
      ) : null}

      {catalog.categories.map((c) => (
        <section
          key={c.id}
          className="rounded-xl border border-border bg-background shadow-sm"
          data-testid="category"
          aria-label={text(c.name)}
        >
          <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
            {editing?.kind === "category" && editing.category?.id === c.id ? (
              <CategoryForm
                initial={c.name["es-MX"]}
                busy={busy}
                onCancel={() => setEditing(null)}
                onSubmit={async (name) => {
                  const body = { version: c.version, name: { ...c.name, "es-MX": name } };
                  if (await write(`/catalog/categories/${c.id}`, "PATCH", body)) setEditing(null);
                }}
              />
            ) : (
              <>
                <h2 className="text-base font-semibold">{text(c.name)}</h2>
                <span className="text-xs text-muted-foreground">
                  {t("count", { count: c.products.length })}
                </span>
                {canWrite ? (
                  <div className="ml-auto flex flex-wrap items-center gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => setEditing({ kind: "product", categoryId: c.id })}
                    >
                      <Plus className="size-4" aria-hidden="true" />
                      {t("newProduct")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setEditing({ kind: "category", category: c })}
                    >
                      <Pencil className="size-4" aria-hidden="true" />
                      {t("rename")}
                    </Button>
                    <ArchiveControl kind="categories" id={c.id} />
                  </div>
                ) : null}
              </>
            )}
          </header>

          {editing?.kind === "product" && editing.categoryId === c.id && !editing.product ? (
            <ProductForm
              categories={catalog.categories}
              categoryId={c.id}
              busy={busy}
              onCancel={() => setEditing(null)}
              groups={catalog.modifier_groups}
              sizeNames={sizeNames}
              onSubmit={async (body, groupIds, sizes) => {
                const created = await write("/catalog/products", "POST", body);
                if (!created) return;
                if (created.id && groupIds.length > 0)
                  await write(`/catalog/products/${created.id}/modifier-groups`, "PUT", {
                    group_ids: groupIds,
                  });
                if (created.id && sizes.length > 0)
                  await write(`/catalog/products/${created.id}/variants`, "PUT", {
                    variants: sizes,
                  });
                setEditing(null);
              }}
            />
          ) : null}

          {c.products.length === 0 ? (
            <p className="px-4 py-4 text-sm text-muted-foreground">{t("emptyCategory")}</p>
          ) : (
            <ul className="divide-y divide-border">
              {c.products.map((p) =>
                editing?.kind === "product" && editing.product?.id === p.id ? (
                  <li key={p.id}>
                    <ProductForm
                      categories={catalog.categories}
                      categoryId={c.id}
                      product={p}
                      busy={busy}
                      onCancel={() => setEditing(null)}
                      groups={catalog.modifier_groups}
                      sizeNames={sizeNames}
                      onSubmit={async (body, groupIds, sizes) => {
                        const patch = { ...body, version: p.version };
                        if (!(await write(`/catalog/products/${p.id}`, "PATCH", patch))) return;
                        const before = [...p.modifier_group_ids].sort().join();
                        if ([...groupIds].sort().join() !== before)
                          await write(`/catalog/products/${p.id}/modifier-groups`, "PUT", {
                            group_ids: groupIds,
                          });
                        const oldSizes = p.variants.map((v) => ({
                          id: v.id,
                          name: v.name,
                          price_minor: v.price_minor,
                        }));
                        if (JSON.stringify(sizes) !== JSON.stringify(oldSizes))
                          await write(`/catalog/products/${p.id}/variants`, "PUT", {
                            variants: sizes,
                          });
                        setEditing(null);
                      }}
                    />
                  </li>
                ) : (
                  <li
                    key={p.id}
                    className="flex flex-wrap items-center gap-3 px-4 py-3"
                    data-testid="product-row"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="flex flex-wrap items-center gap-2 font-medium">
                        {text(p.name)}
                        {!p.is_active ? (
                          <span className="rounded-full bg-muted px-2 py-0.5 text-[10px] font-medium text-muted-foreground">
                            {t("inactive")}
                          </span>
                        ) : null}
                        {p.is_loyalty_eligible ? (
                          <span
                            className="inline-flex items-center text-tenant-accent"
                            title={t("loyalty")}
                          >
                            <Stamp className="size-3.5" aria-hidden="true" />
                            <span className="sr-only">{t("loyalty")}</span>
                          </span>
                        ) : null}
                      </p>
                      {p.modifier_group_ids.length > 0 ? (
                        <p className="text-xs text-muted-foreground" data-testid="product-groups">
                          {catalog.modifier_groups
                            .filter((g) => p.modifier_group_ids.includes(g.id))
                            .map((g) => text(g.name))
                            .join(" · ")}
                        </p>
                      ) : null}
                      {text(p.description) ? (
                        <p className="truncate text-sm text-muted-foreground">
                          {text(p.description)}
                        </p>
                      ) : null}
                    </div>
                    <p
                      className="text-right font-semibold tabular-nums"
                      data-testid="product-price"
                    >
                      {p.variants.length > 0
                        ? p.variants
                            .map(
                              (v) =>
                                `${text(v.name)} ${formatMoney(v.price_minor, catalog.currency, locale)}`,
                            )
                            .join(" · ")
                        : formatMoney(p.price_minor, catalog.currency, locale)}
                    </p>
                    {canWrite ? (
                      <div className="flex items-center gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={busy}
                          onClick={() =>
                            setEditing({ kind: "product", categoryId: c.id, product: p })
                          }
                        >
                          <Pencil className="size-4" aria-hidden="true" />
                          {t("edit")}
                        </Button>
                        <ArchiveControl kind="products" id={p.id} />
                      </div>
                    ) : null}
                  </li>
                ),
              )}
            </ul>
          )}
        </section>
      ))}

      <ModifiersManager
        groups={catalog.modifier_groups}
        categories={catalog.categories}
        currency={catalog.currency}
        canWrite={canWrite}
        busy={busy}
        write={(path, method, body) => write(path, method, body)}
      />
    </div>
  );
}

function CategoryForm({
  initial = "",
  busy,
  onSubmit,
  onCancel,
}: {
  initial?: string;
  busy: boolean;
  onSubmit: (name: string) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("products");
  const [name, setName] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex w-full flex-wrap items-end gap-2"
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (!name.trim()) return setError(t("errors.name"));
        setError(null);
        void onSubmit(name.trim());
      }}
    >
      <label className="flex min-w-56 flex-1 flex-col gap-1 text-sm font-medium">
        {t("categoryName")}
        <input
          className={inputClass}
          value={name}
          maxLength={80}
          onChange={(e) => setName(e.target.value)}
          autoFocus
        />
      </label>
      <Button type="submit" disabled={busy}>
        {busy ? t("saving") : initial ? t("save") : t("create")}
      </Button>
      <Button type="button" variant="ghost" onClick={onCancel}>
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

type SizeRow = { id?: string; name: string; nameEn: string; price: string };

type ProductBody = {
  category_id: string;
  name: Record<string, string>;
  description: Record<string, string | null>;
  price_minor: number;
  sku: string | null;
  is_active: boolean;
  is_loyalty_eligible: boolean;
};

function ProductForm({
  categories,
  categoryId,
  product,
  groups,
  sizeNames,
  busy,
  onSubmit,
  onCancel,
}: {
  categories: Category[];
  categoryId: string;
  product?: Product;
  groups: ModifierGroup[];
  sizeNames: string[];
  busy: boolean;
  onSubmit: (body: ProductBody, groupIds: string[], sizes: VariantBody[]) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("products");
  const [f, setF] = useState({
    nameEs: product?.name["es-MX"] ?? "",
    nameEn: product?.name["en-US"] ?? "",
    descEs: product?.description["es-MX"] ?? "",
    descEn: product?.description["en-US"] ?? "",
    price: product ? minorToInput(product.price_minor) : "",
    sku: product?.sku ?? "",
    category: product?.category_id ?? categoryId,
    active: product?.is_active ?? true,
    loyalty: product?.is_loyalty_eligible ?? true,
  });
  const [groupIds, setGroupIds] = useState<string[]>(product?.modifier_group_ids ?? []);
  // One row per size: the product's own sizes first, then sizes other products
  // use (empty price = this product isn't sold in that size).
  const [sizes, setSizes] = useState<SizeRow[]>(() => {
    const own = (product?.variants ?? []).map((v) => ({
      id: v.id,
      name: v.name["es-MX"] ?? "",
      nameEn: v.name["en-US"] ?? "",
      price: minorToInput(v.price_minor),
    }));
    const taken = new Set(own.map((r) => r.name.toLowerCase()));
    const others = sizeNames
      .filter((n) => !taken.has(n.toLowerCase()))
      .map((n) => ({ name: n, nameEn: "", price: "" }));
    return [...own, ...others];
  });
  const sold = sizes.filter((r) => r.name.trim() && r.price.trim());
  const [error, setError] = useState<string | null>(null);
  const set = <K extends keyof typeof f>(key: K, value: (typeof f)[K]) =>
    setF((prev) => ({ ...prev, [key]: value }));

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.nameEs.trim()) return setError(t("errors.name"));
    const variants: VariantBody[] = [];
    for (const r of sold) {
      const minor = parseToMinor(r.price);
      if (minor === null) return setError(t("errors.sizePrice", { size: r.name.trim() }));
      const name: Record<string, string> = { "es-MX": r.name.trim() };
      if (r.nameEn.trim()) name["en-US"] = r.nameEn.trim();
      variants.push({ ...(r.id ? { id: r.id } : {}), name, price_minor: minor });
    }
    const names = variants.map((v) => v.name["es-MX"]!.toLowerCase());
    if (new Set(names).size !== names.length) return setError(t("errors.sizeDuplicate"));
    // With sizes, the product's own price is the first size's (used for "desde").
    const price = variants.length ? variants[0]!.price_minor : parseToMinor(f.price);
    if (price === null) return setError(t("errors.price"));
    setError(null);
    const name: Record<string, string> = { "es-MX": f.nameEs.trim() };
    if (f.nameEn.trim()) name["en-US"] = f.nameEn.trim();
    void onSubmit(
      {
        category_id: f.category,
        name,
        description: { "es-MX": f.descEs.trim() || null, "en-US": f.descEn.trim() || null },
        price_minor: price,
        sku: f.sku.trim() || null,
        is_active: f.active,
        is_loyalty_eligible: f.loyalty,
      },
      groupIds,
      variants,
    );
  }

  const field = "flex flex-col gap-1 text-sm font-medium";
  return (
    <form
      onSubmit={submit}
      className="grid gap-3 border-b border-border bg-muted/30 p-4 sm:grid-cols-2"
      data-testid="product-form"
      aria-label={product ? t("form.editTitle") : t("form.newTitle")}
    >
      <p className="font-semibold sm:col-span-2">
        {product ? t("form.editTitle") : t("form.newTitle")}
      </p>
      <label className={field}>
        {t("form.nameEs")}
        <input
          className={inputClass}
          value={f.nameEs}
          maxLength={120}
          onChange={(e) => set("nameEs", e.target.value)}
          autoFocus
        />
      </label>
      <label className={field}>
        {t("form.nameEn")}
        <input
          className={inputClass}
          value={f.nameEn}
          maxLength={120}
          onChange={(e) => set("nameEn", e.target.value)}
        />
      </label>
      <label className={field}>
        {t("form.descEs")}
        <input
          className={inputClass}
          value={f.descEs}
          maxLength={600}
          onChange={(e) => set("descEs", e.target.value)}
        />
      </label>
      <label className={field}>
        {t("form.descEn")}
        <input
          className={inputClass}
          value={f.descEn}
          maxLength={600}
          onChange={(e) => set("descEn", e.target.value)}
        />
      </label>
      <label className={field}>
        {t("form.price")}
        <input
          className={inputClass}
          value={sold.length ? "" : f.price}
          inputMode="decimal"
          disabled={sold.length > 0}
          placeholder={sold.length ? t("form.priceFromSizes") : t("form.pricePlaceholder")}
          onChange={(e) => set("price", e.target.value)}
        />
      </label>
      <label className={field}>
        {t("form.category")}
        <select
          className={inputClass}
          value={f.category}
          onChange={(e) => set("category", e.target.value)}
        >
          {categories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name["es-MX"]}
            </option>
          ))}
        </select>
      </label>
      <label className={field}>
        {t("form.sku")}
        <input
          className={inputClass}
          value={f.sku}
          maxLength={40}
          onChange={(e) => set("sku", e.target.value)}
        />
      </label>
      <div className="flex flex-col justify-end gap-2 text-sm">
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={f.active}
            onChange={(e) => set("active", e.target.checked)}
          />
          {t("form.active")}
        </label>
        <label className="flex items-center gap-2">
          <input
            type="checkbox"
            checked={f.loyalty}
            onChange={(e) => set("loyalty", e.target.checked)}
          />
          {t("form.loyaltyEligible")}
        </label>
      </div>
      <fieldset className="flex flex-col gap-2 text-sm sm:col-span-2" data-testid="product-sizes">
        <legend className="mb-1 font-medium">{t("form.sizes")}</legend>
        <p className="text-xs text-muted-foreground">{t("form.sizesHint")}</p>
        {sizes.length > 0 ? (
          <ul className="flex flex-col gap-2">
            {sizes.map((r, i) => (
              <li key={i} className="flex items-center gap-2" data-testid="size-row">
                <input
                  className={`${inputClass} max-w-40`}
                  value={r.name}
                  maxLength={40}
                  placeholder={t("form.sizeName")}
                  aria-label={t("form.sizeName")}
                  onChange={(e) =>
                    setSizes((prev) =>
                      prev.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)),
                    )
                  }
                />
                <input
                  className={`${inputClass} max-w-32`}
                  value={r.price}
                  inputMode="decimal"
                  placeholder={t("form.sizeNotSold")}
                  aria-label={t("form.sizePrice", { size: r.name || "—" })}
                  onChange={(e) =>
                    setSizes((prev) =>
                      prev.map((x, j) => (j === i ? { ...x, price: e.target.value } : x)),
                    )
                  }
                  data-testid="size-price"
                />
                {sold[0] === r && sold.length > 1 ? (
                  <span className="text-xs text-muted-foreground">{t("form.sizeDefault")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
        <div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            onClick={() => setSizes((prev) => [...prev, { name: "", nameEn: "", price: "" }])}
          >
            <Plus className="size-4" aria-hidden="true" />
            {t("form.addSize")}
          </Button>
        </div>
      </fieldset>
      {groups.length > 0 ? (
        <fieldset className="flex flex-col gap-2 text-sm sm:col-span-2">
          <legend className="mb-1 font-medium">{t("form.groups")}</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {groups.map((g) => (
              <label key={g.id} className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={groupIds.includes(g.id)}
                  onChange={(e) =>
                    setGroupIds((prev) =>
                      e.target.checked ? [...prev, g.id] : prev.filter((id) => id !== g.id),
                    )
                  }
                />
                {g.name["es-MX"]}
              </label>
            ))}
          </div>
        </fieldset>
      ) : null}
      {error ? (
        <p role="alert" className="text-sm text-destructive sm:col-span-2">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={busy}>
          {busy ? t("saving") : product ? t("save") : t("create")}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}
