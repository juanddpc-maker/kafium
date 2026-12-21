"use client";

import { CalendarClock, Check, Copy, Loader2, Plus, RefreshCw, Search, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useSession } from "@/components/auth/session-gate";
import { cardUrl, QrCode, StampGrid } from "@/components/club/qr-code";
import { Button } from "@/components/ui/button";
import { authFetch } from "@/lib/session";

import { HabitsDialog } from "./customer-habits";
import { newUuid } from "@/lib/uuid";

type Customer = {
  id: string;
  customer_code: string;
  display_name: string;
  phone: string | null;
  email: string | null;
  status: string;
  balance_stamps: number;
  lifetime_stamps: number;
  rewards_redeemed: number;
  has_card_link: boolean;
  version: number;
};
type Detail = Customer & {
  history: {
    type: string;
    stamps: number;
    reason: string | null;
    order_number: number | null;
    at: string;
  }[];
};
type Rules = {
  is_active: boolean;
  stamps_required: number;
  reward: Record<string, string>;
  version: number;
};

const KNOWN = new Set([
  "customers.phone_taken",
  "customers.email_taken",
  "customers.version_conflict",
  "loyalty.balance_negative",
  "loyalty.version_conflict",
  "auth.forbidden",
]);

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function CustomersManager({ slug }: { slug: string }) {
  const t = useTranslations("customers");
  const locale = useLocale();
  const { me, apiPrefix } = useSession();
  const can = (p: string) => me.permissions.includes(p);
  const [query, setQuery] = useState("");
  const [list, setList] = useState<Customer[] | null>(null);
  const [rules, setRules] = useState<Rules | null>(null);
  const [selected, setSelected] = useState<Detail | null>(null);
  // "Cuándo viene" window: double click on a customer, or its button in the detail.
  const [habitsFor, setHabitsFor] = useState<{ id: string; name: string } | null>(null);
  const [link, setLink] = useState<{ id: string; url: string } | null>(null);
  const [creating, setCreating] = useState(false);
  const [notice, setNotice] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const errorText = useCallback(
    async (res: Response) => {
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      if (KNOWN.has(code)) return t(`errors.${code.replaceAll(".", "_")}`);
      return res.status === 422 ? t("errors.validation") : t("errors.generic");
    },
    [t],
  );

  const fetchList = useCallback(
    async (q: string) => {
      const res = await authFetch(apiPrefix, `/customers?q=${encodeURIComponent(q)}`).catch(
        () => null,
      );
      return res?.ok ? ((await res.json()) as Customer[]) : null;
    },
    [apiPrefix],
  );

  useEffect(() => {
    if (!can("customers.read")) return;
    let cancelled = false;
    Promise.all([
      fetchList(""),
      authFetch(apiPrefix, "/loyalty/settings").then((r) =>
        r.ok ? (r.json() as Promise<Rules>) : null,
      ),
    ])
      .then(([customers, settings]) => {
        if (cancelled) return;
        setList(customers ?? []);
        setRules(settings);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- load once per prefix
  }, [apiPrefix, fetchList]);

  async function open(id: string) {
    const res = await authFetch(apiPrefix, `/customers/${id}`);
    if (res.ok) setSelected((await res.json()) as Detail);
  }

  async function refresh(id?: string) {
    setList((await fetchList(query)) ?? []);
    if (id) await open(id);
  }

  async function search(e: FormEvent) {
    e.preventDefault();
    setList(null);
    setList((await fetchList(query)) ?? []);
  }

  async function send(path: string, method: string, body?: unknown, idempotent = false) {
    setBusy(true);
    setNotice(null);
    try {
      const res = await authFetch(apiPrefix, path, {
        method,
        body: body === undefined ? undefined : JSON.stringify(body),
        headers: idempotent ? { "Idempotency-Key": newUuid() } : undefined,
      });
      if (!res.ok) {
        setNotice({ tone: "error", text: await errorText(res) });
        return null;
      }
      return res.json();
    } catch {
      setNotice({ tone: "error", text: t("errors.generic") });
      return null;
    } finally {
      setBusy(false);
    }
  }

  if (!can("customers.read")) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }

  const required = rules?.stamps_required ?? 10;

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_420px]">
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap gap-2">
          <form onSubmit={search} className="flex min-w-64 flex-1 gap-2" role="search">
            <input
              className={inputClass}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder={t("search")}
              aria-label={t("search")}
            />
            <Button type="submit" variant="outline">
              <Search className="size-4" aria-hidden="true" />
              {t("searchButton")}
            </Button>
          </form>
          {can("customers.write") ? (
            <Button onClick={() => setCreating(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t("new")}
            </Button>
          ) : null}
        </div>

        {notice ? (
          <p
            role={notice.tone === "error" ? "alert" : "status"}
            data-testid="customers-notice"
            className={
              notice.tone === "error"
                ? "rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
                : "rounded-lg border border-success/40 bg-success/10 p-3 text-sm text-success"
            }
          >
            {notice.text}
          </p>
        ) : null}

        {creating ? (
          <NewCustomerForm
            busy={busy}
            onCancel={() => setCreating(false)}
            onSubmit={async (body) => {
              const created = (await send("/customers", "POST", body)) as {
                customer: Customer;
                card_token: string;
              } | null;
              if (!created) return;
              setCreating(false);
              setLink({
                id: created.customer.id,
                url: cardUrl(window.location.origin, slug, created.card_token),
              });
              await refresh(created.customer.id);
            }}
          />
        ) : null}

        {list === null ? (
          <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            {t("loading")}
          </p>
        ) : list.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            {query ? t("noResults") : t("empty")}
          </p>
        ) : (
          <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-background shadow-sm">
            {list.map((c) => (
              <li key={c.id}>
                <button
                  type="button"
                  onClick={() => {
                    setLink(null);
                    void open(c.id);
                  }}
                  onDoubleClick={() => setHabitsFor({ id: c.id, name: c.display_name })}
                  title={t("doubleClickHint")}
                  className="flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-muted/50"
                  data-testid="customer-row"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{c.display_name}</p>
                    <p className="text-xs text-muted-foreground">
                      <span className="font-mono">{c.customer_code}</span>
                      {c.phone ? ` · ${c.phone}` : ""}
                      {c.status === "BLOCKED" ? ` · ${t("blocked")}` : ""}
                    </p>
                  </div>
                  <span className="rounded-full bg-tenant-accent/15 px-3 py-1 text-xs font-semibold tabular-nums text-tenant-accent">
                    {t("stampsOf", { balance: c.balance_stamps, required })}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}

        {rules && can("loyalty.adjust") ? (
          <RulesForm
            key={rules.version}
            rules={rules}
            busy={busy}
            onSave={async (body) => {
              const saved = (await send("/loyalty/settings", "PUT", body)) as Rules | null;
              if (saved) {
                setRules(saved);
                setNotice({ tone: "ok", text: t("saved") });
              } else {
                const fresh = await authFetch(apiPrefix, "/loyalty/settings");
                if (fresh.ok) setRules((await fresh.json()) as Rules);
              }
            }}
          />
        ) : null}
      </div>

      {selected ? (
        <aside
          className="flex flex-col gap-4 self-start rounded-2xl border border-border bg-background p-5 shadow-sm xl:sticky xl:top-20"
          data-testid="customer-detail"
          aria-label={selected.display_name}
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <h2 className="text-lg font-semibold">{selected.display_name}</h2>
              <p className="text-sm text-muted-foreground">
                {t("code")}:{" "}
                <span className="font-mono font-semibold">{selected.customer_code}</span>
              </p>
              {selected.phone ? (
                <p className="text-sm text-muted-foreground">{selected.phone}</p>
              ) : null}
            </div>
            <Button
              variant="ghost"
              size="icon"
              aria-label={t("close")}
              onClick={() => setSelected(null)}
            >
              <X className="size-4" aria-hidden="true" />
            </Button>
          </div>

          <div className="rounded-xl bg-muted/50 p-4">
            <p className="mb-2 text-sm font-medium" data-testid="detail-stamps">
              {t("stamps")}: {t("stampsOf", { balance: selected.balance_stamps, required })}
            </p>
            <StampGrid balance={selected.balance_stamps} required={required} />
            <p className="mt-2 text-sm font-medium" data-testid="detail-rewards">
              {t("rewards", { count: selected.rewards_redeemed })}
            </p>
            <Button
              variant="outline"
              size="sm"
              className="mt-3"
              onClick={() => setHabitsFor({ id: selected.id, name: selected.display_name })}
              data-testid="habits-open"
            >
              <CalendarClock className="size-4" aria-hidden="true" />
              {t("habits")}
            </Button>
          </div>

          {link && link.id === selected.id ? (
            <div
              className="flex flex-col items-center gap-2 rounded-xl border border-tenant-accent/40 p-4"
              data-testid="card-link"
            >
              <p className="text-sm font-semibold">{t("cardTitle")}</p>
              <QrCode value={link.url} label={t("cardTitle")} size={180} />
              <p className="text-center text-xs text-muted-foreground">{t("cardHint")}</p>
              <CopyButton value={link.url} label={t("copy")} done={t("copied")} />
              <input
                readOnly
                value={link.url}
                className={`${inputClass} text-xs`}
                data-testid="card-url"
                aria-label={t("cardTitle")}
              />
            </div>
          ) : can("customers.write") ? (
            <div>
              <Button
                variant="outline"
                className="w-full"
                disabled={busy}
                onClick={async () => {
                  const res = (await send(`/customers/${selected.id}/card-link`, "POST")) as {
                    card_token: string;
                  } | null;
                  if (res)
                    setLink({
                      id: selected.id,
                      url: cardUrl(window.location.origin, slug, res.card_token),
                    });
                }}
              >
                <RefreshCw className="size-4" aria-hidden="true" />
                {t("newLink")}
              </Button>
              <p className="mt-1 text-xs text-muted-foreground">{t("newLinkHint")}</p>
            </div>
          ) : null}

          {can("loyalty.adjust") ? (
            <AdjustForm
              busy={busy}
              onSubmit={async (stamps, reason) => {
                const res = await send(
                  `/customers/${selected.id}/adjust`,
                  "POST",
                  { stamps, reason },
                  true,
                );
                if (res) await refresh(selected.id);
                return Boolean(res);
              }}
            />
          ) : null}

          <section>
            <h3 className="mb-2 text-sm font-semibold">{t("history")}</h3>
            {selected.history.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("noHistory")}</p>
            ) : (
              <ul className="divide-y divide-border text-sm" data-testid="customer-history">
                {selected.history.map((h, i) => (
                  <li key={i} className="flex justify-between gap-2 py-2">
                    <span className="min-w-0">
                      {t(`types.${h.type}`)}
                      {h.order_number ? ` · ${t("order", { number: h.order_number })}` : ""}
                      {h.reason ? ` · ${h.reason}` : ""}
                      <span className="block text-xs text-muted-foreground">
                        {new Intl.DateTimeFormat(locale, {
                          dateStyle: "medium",
                          timeStyle: "short",
                        }).format(new Date(h.at))}
                      </span>
                    </span>
                    <span className="font-semibold tabular-nums">
                      {h.stamps > 0 ? `+${h.stamps}` : h.stamps}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </aside>
      ) : null}
      <HabitsDialog customer={habitsFor} onClose={() => setHabitsFor(null)} />
    </div>
  );
}

function CopyButton({ value, label, done }: { value: string; label: string; done: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Button
      variant="outline"
      size="sm"
      onClick={() =>
        navigator.clipboard
          ?.writeText(value)
          .then(() => setCopied(true))
          .catch(() => undefined)
      }
    >
      {copied ? (
        <Check className="size-4" aria-hidden="true" />
      ) : (
        <Copy className="size-4" aria-hidden="true" />
      )}
      {copied ? done : label}
    </Button>
  );
}

function NewCustomerForm({
  busy,
  onSubmit,
  onCancel,
}: {
  busy: boolean;
  onSubmit: (body: {
    display_name: string;
    phone: string | null;
    email: string | null;
    marketing_opt_in: boolean;
  }) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("customers");
  const [f, setF] = useState({ name: "", phone: "", email: "", optIn: false });
  return (
    <form
      className="grid gap-3 rounded-xl border border-border bg-muted/30 p-4 sm:grid-cols-2"
      data-testid="customer-form"
      onSubmit={(e) => {
        e.preventDefault();
        if (!f.name.trim()) return;
        void onSubmit({
          display_name: f.name.trim(),
          phone: f.phone.trim() || null,
          email: f.email.trim() || null,
          marketing_opt_in: f.optIn,
        });
      }}
    >
      <label className="flex flex-col gap-1 text-sm font-medium sm:col-span-2">
        {t("name")}
        <input
          className={inputClass}
          value={f.name}
          maxLength={80}
          required
          autoFocus
          onChange={(e) => setF({ ...f, name: e.target.value })}
        />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("phone")}
        <input
          className={inputClass}
          value={f.phone}
          inputMode="tel"
          maxLength={30}
          onChange={(e) => setF({ ...f, phone: e.target.value })}
        />
        <span className="text-xs font-normal text-muted-foreground">{t("phoneHint")}</span>
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("email")}
        <input
          className={inputClass}
          value={f.email}
          type="email"
          maxLength={254}
          onChange={(e) => setF({ ...f, email: e.target.value })}
        />
      </label>
      <label className="flex items-center gap-2 text-sm sm:col-span-2">
        <input
          type="checkbox"
          checked={f.optIn}
          onChange={(e) => setF({ ...f, optIn: e.target.checked })}
        />
        {t("optIn")}
      </label>
      <div className="flex gap-2 sm:col-span-2">
        <Button type="submit" disabled={busy}>
          {busy ? t("saving") : t("create")}
        </Button>
        <Button type="button" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

function AdjustForm({
  busy,
  onSubmit,
}: {
  busy: boolean;
  onSubmit: (stamps: number, reason: string) => Promise<boolean>;
}) {
  const t = useTranslations("customers");
  const [stamps, setStamps] = useState("");
  const [reason, setReason] = useState("");
  const n = Number.parseInt(stamps, 10);
  const valid = Number.isInteger(n) && n !== 0 && Math.abs(n) <= 50 && reason.trim().length > 0;
  return (
    <form
      className="flex flex-col gap-2 rounded-xl border border-border p-3"
      onSubmit={async (e) => {
        e.preventDefault();
        if (valid && (await onSubmit(n, reason.trim()))) {
          setStamps("");
          setReason("");
        }
      }}
    >
      <p className="text-sm font-semibold">{t("adjustTitle")}</p>
      <div className="flex gap-2">
        <label className="flex w-28 flex-col gap-1 text-xs font-medium">
          {t("adjustStamps")}
          <input
            className={inputClass}
            value={stamps}
            inputMode="numeric"
            onChange={(e) => setStamps(e.target.value)}
          />
        </label>
        <label className="flex flex-1 flex-col gap-1 text-xs font-medium">
          {t("adjustReason")}
          <input
            className={inputClass}
            value={reason}
            maxLength={200}
            onChange={(e) => setReason(e.target.value)}
          />
        </label>
      </div>
      <Button type="submit" variant="outline" size="sm" disabled={busy || !valid}>
        {t("adjust")}
      </Button>
    </form>
  );
}

function RulesForm({
  rules,
  busy,
  onSave,
}: {
  rules: Rules;
  busy: boolean;
  onSave: (body: unknown) => Promise<void>;
}) {
  const t = useTranslations("customers");
  const [f, setF] = useState({
    active: rules.is_active,
    required: String(rules.stamps_required),
    reward: rules.reward["es-MX"] ?? "",
    rewardEn: rules.reward["en-US"] ?? "",
  });
  const n = Number.parseInt(f.required, 10);
  return (
    <form
      className="grid gap-3 rounded-xl border border-border bg-background p-4 shadow-sm sm:grid-cols-2"
      data-testid="rules-form"
      onSubmit={(e) => {
        e.preventDefault();
        const reward: Record<string, string> = { "es-MX": f.reward.trim() };
        if (f.rewardEn.trim()) reward["en-US"] = f.rewardEn.trim();
        void onSave({ version: rules.version, is_active: f.active, stamps_required: n, reward });
      }}
    >
      <p className="font-semibold sm:col-span-2">{t("rulesTitle")}</p>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("rulesRequired")}
        <input
          className={inputClass}
          value={f.required}
          inputMode="numeric"
          onChange={(e) => setF({ ...f, required: e.target.value })}
        />
      </label>
      <label className="flex items-center gap-2 self-end pb-2 text-sm">
        <input
          type="checkbox"
          checked={f.active}
          onChange={(e) => setF({ ...f, active: e.target.checked })}
        />
        {t("rulesActive")}
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("rulesReward")}
        <input
          className={inputClass}
          value={f.reward}
          maxLength={120}
          onChange={(e) => setF({ ...f, reward: e.target.value })}
        />
      </label>
      <label className="flex flex-col gap-1 text-sm font-medium">
        {t("rulesRewardEn")}
        <input
          className={inputClass}
          value={f.rewardEn}
          maxLength={120}
          onChange={(e) => setF({ ...f, rewardEn: e.target.value })}
        />
      </label>
      <div className="sm:col-span-2">
        <Button
          type="submit"
          variant="outline"
          disabled={busy || !(n >= 2 && n <= 50) || !f.reward.trim()}
        >
          {t("rulesSave")}
        </Button>
      </div>
    </form>
  );
}
