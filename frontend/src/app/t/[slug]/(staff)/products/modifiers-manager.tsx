"use client";

import { AlertTriangle, Archive, Coffee, Pencil, Plus } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { formatMoney, minorToInput, parseToMinor } from "@/lib/money";

export type ModifierOption = {
  id: string;
  name: Record<string, string>;
  price_delta_minor: number;
  is_default: boolean;
  is_active: boolean;
  version: number;
};
export type ModifierGroup = {
  id: string;
  name: Record<string, string>;
  selection: "SINGLE" | "MULTIPLE";
  is_required: boolean;
  max_select: number;
  version: number;
  options: ModifierOption[];
};

type Write = (path: string, method: "POST" | "PATCH" | "PUT", body?: unknown) => Promise<unknown>;

/** Just what the group form needs to list drinks by category. */
export type ProductChoice = {
  id: string;
  name: Record<string, string>;
  modifier_group_ids: string[];
};
export type CategoryChoice = {
  id: string;
  name: Record<string, string>;
  products: ProductChoice[];
};

type Editing =
  | { kind: "group"; group?: ModifierGroup }
  | { kind: "products"; groupId: string }
  | { kind: "option"; groupId: string; option?: ModifierOption };

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

/** Sizes, milks and extras: groups of options that change a product's price. */
export function ModifiersManager({
  groups,
  categories,
  currency,
  canWrite,
  busy,
  write,
}: {
  groups: ModifierGroup[];
  categories: CategoryChoice[];
  currency: string;
  canWrite: boolean;
  busy: boolean;
  write: Write;
}) {
  const t = useTranslations("modifiers");
  const locale = useLocale();
  const [editing, setEditing] = useState<Editing | null>(null);
  const [confirming, setConfirming] = useState<string | null>(null);
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";

  async function archive(path: string) {
    setConfirming(null);
    await write(path, "POST");
  }

  const ArchiveControl = ({ id, path }: { id: string; path: string }) =>
    confirming === id ? (
      <span className="flex items-center gap-1">
        <span className="text-xs text-muted-foreground">{t("confirmArchive")}</span>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void archive(path)}>
          {t("yes")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setConfirming(null)}>
          {t("cancel")}
        </Button>
      </span>
    ) : (
      <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirming(id)}>
        <Archive className="size-4" aria-hidden="true" />
        {t("archive")}
      </Button>
    );

  return (
    <section
      className="rounded-xl border border-border bg-background shadow-sm"
      data-testid="modifiers-manager"
      aria-label={t("title")}
    >
      <header className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-3">
        <div className="min-w-0 flex-1">
          <h2 className="text-base font-semibold">{t("title")}</h2>
          <p className="text-sm text-muted-foreground">{t("desc")}</p>
        </div>
        {canWrite ? (
          <Button size="sm" disabled={busy} onClick={() => setEditing({ kind: "group" })}>
            <Plus className="size-4" aria-hidden="true" />
            {t("newGroup")}
          </Button>
        ) : null}
      </header>

      {editing?.kind === "group" && !editing.group ? (
        <GroupForm
          busy={busy}
          onCancel={() => setEditing(null)}
          onSubmit={async (body) => {
            if (await write("/catalog/modifier-groups", "POST", body)) setEditing(null);
          }}
        />
      ) : null}

      {groups.length === 0 ? (
        <p className="px-4 py-4 text-sm text-muted-foreground">{t("empty")}</p>
      ) : null}

      <div className="divide-y divide-border">
        {groups.map((g) => (
          <div key={g.id} className="px-4 py-3" data-testid="modifier-group">
            {editing?.kind === "group" && editing.group?.id === g.id ? (
              <GroupForm
                group={g}
                busy={busy}
                onCancel={() => setEditing(null)}
                onSubmit={async (body) => {
                  const patch = {
                    version: g.version,
                    name: { ...g.name, ...body.name },
                    is_required: body.is_required,
                    max_select: body.max_select,
                  };
                  if (await write(`/catalog/modifier-groups/${g.id}`, "PATCH", patch))
                    setEditing(null);
                }}
              />
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="font-medium">{text(g.name)}</h3>
                <GroupReach
                  count={
                    categories
                      .flatMap((c) => c.products)
                      .filter((p) => p.modifier_group_ids.includes(g.id)).length
                  }
                />
                <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                  {g.selection === "SINGLE" ? t("single") : t("multiple", { max: g.max_select })}
                </span>
                {g.is_required ? (
                  <span className="rounded-full bg-tenant-accent/15 px-2 py-0.5 text-[11px] font-medium text-tenant-accent">
                    {t("required")}
                  </span>
                ) : null}
                {canWrite ? (
                  <div className="ml-auto flex flex-wrap items-center gap-1">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => setEditing({ kind: "option", groupId: g.id })}
                    >
                      <Plus className="size-4" aria-hidden="true" />
                      {t("newOption")}
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={busy}
                      onClick={() => setEditing({ kind: "products", groupId: g.id })}
                      data-testid="group-products-edit"
                    >
                      <Coffee className="size-4" aria-hidden="true" />
                      {t("chooseProducts")}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setEditing({ kind: "group", group: g })}
                    >
                      <Pencil className="size-4" aria-hidden="true" />
                      {t("edit")}
                    </Button>
                    <ArchiveControl id={g.id} path={`/catalog/modifier-groups/${g.id}/archive`} />
                  </div>
                ) : null}
              </div>
            )}

            {editing?.kind === "products" && editing.groupId === g.id ? (
              <GroupProducts
                groupId={g.id}
                categories={categories}
                busy={busy}
                text={text}
                onCancel={() => setEditing(null)}
                onSubmit={async (ids) => {
                  if (
                    await write(`/catalog/modifier-groups/${g.id}/products`, "PUT", {
                      product_ids: ids,
                    })
                  )
                    setEditing(null);
                }}
              />
            ) : null}

            {editing?.kind === "option" && editing.groupId === g.id && !editing.option ? (
              <OptionForm
                busy={busy}
                onCancel={() => setEditing(null)}
                onSubmit={async (body) => {
                  if (await write(`/catalog/modifier-groups/${g.id}/options`, "POST", body))
                    setEditing(null);
                }}
              />
            ) : null}

            {g.options.length === 0 ? (
              <p className="mt-2 text-sm text-muted-foreground">{t("noOptions")}</p>
            ) : (
              <ul className="mt-2 flex flex-col gap-1">
                {g.options.map((o) =>
                  editing?.kind === "option" && editing.option?.id === o.id ? (
                    <li key={o.id}>
                      <OptionForm
                        option={o}
                        busy={busy}
                        onCancel={() => setEditing(null)}
                        onSubmit={async (body) => {
                          const patch = {
                            ...body,
                            name: { ...o.name, ...body.name },
                            version: o.version,
                          };
                          if (await write(`/catalog/modifier-options/${o.id}`, "PATCH", patch))
                            setEditing(null);
                        }}
                      />
                    </li>
                  ) : (
                    <li
                      key={o.id}
                      className="flex flex-wrap items-center gap-2 rounded-lg bg-muted/40 px-3 py-1.5 text-sm"
                      data-testid="modifier-option"
                    >
                      <span className="font-medium">{text(o.name)}</span>
                      {o.is_default ? (
                        <span className="text-xs text-muted-foreground">{t("default")}</span>
                      ) : null}
                      <span className="ml-auto tabular-nums" data-testid="modifier-option-price">
                        {o.price_delta_minor > 0
                          ? `+${formatMoney(o.price_delta_minor, currency, locale)}`
                          : t("noCharge")}
                      </span>
                      {canWrite ? (
                        <span className="flex items-center gap-1">
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={busy}
                            onClick={() => setEditing({ kind: "option", groupId: g.id, option: o })}
                          >
                            <Pencil className="size-4" aria-hidden="true" />
                            <span className="sr-only">{t("edit")}</span>
                          </Button>
                          <ArchiveControl
                            id={o.id}
                            path={`/catalog/modifier-options/${o.id}/archive`}
                          />
                        </span>
                      ) : null}
                    </li>
                  ),
                )}
              </ul>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}

type GroupBody = {
  name: Record<string, string>;
  selection: "SINGLE" | "MULTIPLE";
  is_required: boolean;
  max_select: number;
};

function GroupForm({
  group,
  busy,
  onSubmit,
  onCancel,
}: {
  group?: ModifierGroup;
  busy: boolean;
  onSubmit: (body: GroupBody) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("modifiers");
  const [name, setName] = useState(group?.name["es-MX"] ?? "");
  const [selection, setSelection] = useState<"SINGLE" | "MULTIPLE">(group?.selection ?? "SINGLE");
  const [required, setRequired] = useState(group?.is_required ?? false);
  const [max, setMax] = useState(String(group?.max_select ?? 3));
  const [error, setError] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    const maxSelect = selection === "SINGLE" ? 1 : Number.parseInt(max, 10);
    if (!Number.isInteger(maxSelect) || maxSelect < 1 || maxSelect > 20)
      return setError(t("errors.max"));
    setError(null);
    void onSubmit({
      name: { "es-MX": name.trim() },
      selection,
      is_required: required,
      max_select: maxSelect,
    });
  }

  return (
    <form
      onSubmit={submit}
      className="my-2 grid gap-3 rounded-lg bg-muted/30 p-3 sm:grid-cols-2"
      data-testid="group-form"
    >
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("groupName")}
        <input
          className={inputClass}
          value={name}
          maxLength={60}
          placeholder={t("groupPlaceholder")}
          onChange={(e) => setName(e.target.value)}
          autoFocus
        />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("selection")}
        <select
          className={inputClass}
          value={selection}
          disabled={Boolean(group)}
          onChange={(e) => setSelection(e.target.value as "SINGLE" | "MULTIPLE")}
        >
          <option value="SINGLE">{t("selectionSingle")}</option>
          <option value="MULTIPLE">{t("selectionMultiple")}</option>
        </select>
      </label>
      {selection === "MULTIPLE" ? (
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("maxSelect")}
          <input
            className={inputClass}
            value={max}
            inputMode="numeric"
            onChange={(e) => setMax(e.target.value)}
          />
        </label>
      ) : null}
      <label className="flex items-center gap-2 self-end text-sm">
        <input type="checkbox" checked={required} onChange={(e) => setRequired(e.target.checked)} />
        {t("isRequired")}
      </label>
      {error ? (
        <p role="alert" className="text-sm text-destructive sm:col-span-2">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={busy}>
          {busy ? t("saving") : group ? t("save") : t("create")}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

type OptionBody = { name: Record<string, string>; price_delta_minor: number; is_default: boolean };

function OptionForm({
  option,
  busy,
  onSubmit,
  onCancel,
}: {
  option?: ModifierOption;
  busy: boolean;
  onSubmit: (body: OptionBody) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("modifiers");
  const [name, setName] = useState(option?.name["es-MX"] ?? "");
  const [price, setPrice] = useState(option ? minorToInput(option.price_delta_minor) : "0");
  const [isDefault, setIsDefault] = useState(option?.is_default ?? false);
  const [error, setError] = useState<string | null>(null);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    const delta = parseToMinor(price.trim() === "" ? "0" : price);
    if (delta === null) return setError(t("errors.price"));
    setError(null);
    void onSubmit({
      name: { "es-MX": name.trim() },
      price_delta_minor: delta,
      is_default: isDefault,
    });
  }

  return (
    <form
      onSubmit={submit}
      className="my-2 flex flex-wrap items-end gap-2 rounded-lg bg-muted/30 p-3"
      data-testid="option-form"
    >
      <label className="flex min-w-40 flex-1 flex-col gap-1 text-sm font-medium">
        {t("optionName")}
        <input
          className={inputClass}
          value={name}
          maxLength={60}
          placeholder={t("optionPlaceholder")}
          onChange={(e) => setName(e.target.value)}
          autoFocus
        />
      </label>
      <label className="flex w-36 flex-col gap-1 text-sm font-medium">
        {t("priceDelta")}
        <input
          className={inputClass}
          value={price}
          inputMode="decimal"
          onChange={(e) => setPrice(e.target.value)}
        />
      </label>
      <label className="flex h-9 items-center gap-2 text-sm">
        <input
          type="checkbox"
          checked={isDefault}
          onChange={(e) => setIsDefault(e.target.checked)}
        />
        {t("isDefault")}
      </label>
      <Button type="submit" disabled={busy}>
        {busy ? t("saving") : option ? t("save") : t("add")}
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

/** "En 13 bebidas", or a warning when the group is on no drink (so it never shows at the POS). */
function GroupReach({ count }: { count: number }) {
  const t = useTranslations("modifiers");
  return count > 0 ? (
    <span className="text-xs text-muted-foreground" data-testid="group-reach">
      {t("reach", { count })}
    </span>
  ) : (
    <span
      className="inline-flex items-center gap-1 rounded-full bg-warning/15 px-2 py-0.5 text-[11px] font-medium text-warning"
      data-testid="group-reach"
    >
      <AlertTriangle className="size-3" aria-hidden="true" />
      {t("reachNone")}
    </span>
  );
}

/** Pick, from the group's side, which drinks offer it: per drink, per category or all. */
function GroupProducts({
  groupId,
  categories,
  busy,
  text,
  onSubmit,
  onCancel,
}: {
  groupId: string;
  categories: CategoryChoice[];
  busy: boolean;
  text: (v: Record<string, string>) => string;
  onSubmit: (ids: string[]) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("modifiers");
  const all = categories.flatMap((c) => c.products);
  const [picked, setPicked] = useState<Set<string>>(
    () => new Set(all.filter((p) => p.modifier_group_ids.includes(groupId)).map((p) => p.id)),
  );
  const setMany = (ids: string[], on: boolean) =>
    setPicked((prev) => {
      const next = new Set(prev);
      for (const id of ids) {
        if (on) next.add(id);
        else next.delete(id);
      }
      return next;
    });

  return (
    <form
      className="mt-3 flex flex-col gap-3 rounded-lg border border-border bg-muted/30 p-3"
      data-testid="group-products"
      onSubmit={(e) => {
        e.preventDefault();
        void onSubmit(all.filter((p) => picked.has(p.id)).map((p) => p.id));
      }}
    >
      <div className="flex flex-wrap items-center gap-2">
        <p className="flex-1 text-sm font-medium">{t("chooseProductsTitle")}</p>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() =>
            setMany(
              all.map((p) => p.id),
              true,
            )
          }
        >
          {t("selectAll")}
        </Button>
        <Button
          type="button"
          size="sm"
          variant="ghost"
          onClick={() =>
            setMany(
              all.map((p) => p.id),
              false,
            )
          }
        >
          {t("selectNone")}
        </Button>
      </div>
      {categories
        .filter((c) => c.products.length > 0)
        .map((c) => {
          const ids = c.products.map((p) => p.id);
          const allOn = ids.every((id) => picked.has(id));
          return (
            <fieldset key={c.id} className="flex flex-col gap-1.5 text-sm">
              <legend className="mb-1">
                <label className="flex items-center gap-2 font-semibold">
                  <input
                    type="checkbox"
                    checked={allOn}
                    onChange={(e) => setMany(ids, e.target.checked)}
                  />
                  {text(c.name)}
                </label>
              </legend>
              <div className="flex flex-wrap gap-x-4 gap-y-1.5 pl-6">
                {c.products.map((p) => (
                  <label key={p.id} className="flex items-center gap-2">
                    <input
                      type="checkbox"
                      checked={picked.has(p.id)}
                      onChange={(e) => setMany([p.id], e.target.checked)}
                    />
                    {text(p.name)}
                  </label>
                ))}
              </div>
            </fieldset>
          );
        })}
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={busy} data-testid="group-products-save">
          {busy ? t("saving") : t("saveProducts", { count: picked.size })}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}
