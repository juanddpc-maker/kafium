"use client";

import {
  Building2,
  KeyRound,
  Loader2,
  Palette,
  Plus,
  ShoppingBag,
  Store,
  Users,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import {
  type ChangeEvent,
  type FormEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useState,
} from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { BranchMap, type Pin } from "@/components/maps/branch-map";
import {
  type BranchAddress,
  STATE_CENTERS,
  STATES,
  formatAddress,
  formatPhone,
} from "@/lib/branch-address";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

type Colors = { primary: string; secondary: string; accent: string; background: string };
type Settings = {
  slug: string;
  commercial_name: string;
  tagline: Record<string, string>;
  time_zone: string;
  colors: Colors;
  version: number;
  time_zones: string[];
  online_ordering_enabled: boolean;
};
type Branch = {
  id: string;
  code: string;
  name: string;
  time_zone: string;
  is_active: boolean;
  version: number;
  address: BranchAddress;
  phone: string | null;
};
type BranchValues = {
  code: string;
  name: string;
  time_zone: string;
  address: BranchAddress;
  phone: string | null;
};
type Staff = {
  id: string;
  username: string;
  display_name: string | null;
  role: string | null;
  is_active: boolean;
  last_login_at: string | null;
  is_me: boolean;
};
type StaffList = { staff: Staff[]; roles: { key: string; name: Record<string, string> }[] };
type Notice = { tone: "ok" | "error"; text: string } | null;
type Send = (path: string, method: "POST" | "PUT" | "PATCH", body: unknown) => Promise<boolean>;

const KNOWN_ERRORS = new Set([
  "settings.version_conflict",
  "settings.not_found",
  "settings.branch_code_taken",
  "settings.last_branch",
  "staff.username_taken",
  "staff.username_invalid",
  "staff.role_invalid",
  "staff.owner_only",
  "staff.not_yourself",
  "staff.last_owner",
  "staff.not_found",
  "auth.password.too_short",
  "auth.password.too_long",
  "auth.password.too_common",
  "auth.forbidden",
]);

const inputClass =
  "h-9 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";
const fieldClass = "flex flex-col gap-1 text-sm font-medium";

export function SettingsManager() {
  const t = useTranslations("settings");
  const router = useRouter();
  const { me, apiPrefix } = useSession();
  const canSettings = me.permissions.includes("settings.manage");
  const canStaff = me.permissions.includes("staff.manage");
  const [settings, setSettings] = useState<Settings | null>(null);
  const [branches, setBranches] = useState<Branch[] | null>(null);
  const [staff, setStaff] = useState<StaffList | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);

  const fetchAll = useCallback(async () => {
    const get = async <T,>(path: string): Promise<T | null> => {
      try {
        const res = await authFetch(apiPrefix, path);
        return res.ok ? ((await res.json()) as T) : null;
      } catch {
        return null;
      }
    };
    return Promise.all([
      canSettings ? get<Settings>("/settings") : Promise.resolve(null),
      canSettings ? get<Branch[]>("/settings/branches") : Promise.resolve(null),
      canStaff ? get<StaffList>("/staff") : Promise.resolve(null),
    ]);
  }, [apiPrefix, canSettings, canStaff]);

  const apply = useCallback(([s, b, st]: [Settings | null, Branch[] | null, StaffList | null]) => {
    setSettings(s);
    setBranches(b);
    setStaff(st);
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetchAll().then((r) => {
      if (!cancelled) apply(r);
    });
    return () => {
      cancelled = true;
    };
  }, [fetchAll, apply]);

  const send: Send = async (path, method, body) => {
    setBusy(true);
    setNotice(null);
    try {
      const res = await authFetch(apiPrefix, path, { method, body: JSON.stringify(body) });
      if (res.ok) {
        setNotice({ tone: "ok", text: t("saved") });
        apply(await fetchAll());
        router.refresh(); // name, colours and branches also show in the shell
        return true;
      }
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      setNotice({
        tone: "error",
        text: KNOWN_ERRORS.has(code)
          ? t(`errors.${code.replaceAll(".", "_")}`)
          : t("errors.generic"),
      });
      if (code === "settings.version_conflict") apply(await fetchAll());
      return false;
    } catch {
      setNotice({ tone: "error", text: t("errors.generic") });
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (!canSettings && !canStaff) {
    return (
      <p role="alert" className="rounded-xl border border-warning/40 bg-warning/10 p-5 text-sm">
        {t("noAccess")}
      </p>
    );
  }
  if ((canSettings && (!settings || !branches)) || (canStaff && !staff)) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />
        {t("loading")}
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-6" data-testid="settings-manager">
      {notice ? (
        <p
          role={notice.tone === "error" ? "alert" : "status"}
          data-testid="settings-notice"
          className={
            notice.tone === "error"
              ? "sticky top-16 z-10 rounded-lg border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
              : "sticky top-16 z-10 rounded-lg border border-success/40 bg-success/10 p-3 text-sm text-success"
          }
        >
          {notice.text}
        </p>
      ) : null}
      {settings ? (
        <ProfileForm key={settings.version} settings={settings} busy={busy} send={send} />
      ) : null}
      {settings ? <OnlineCard settings={settings} busy={busy} send={send} /> : null}
      {settings && branches ? (
        <BranchesCard branches={branches} zones={settings.time_zones} busy={busy} send={send} />
      ) : null}
      {staff ? <StaffCard list={staff} busy={busy} send={send} /> : null}
    </div>
  );
}

/** Orders from the customer's link: one switch, saved at once. */
function OnlineCard({ settings, busy, send }: { settings: Settings; busy: boolean; send: Send }) {
  const t = useTranslations("settings.online");
  const on = settings.online_ordering_enabled;
  return (
    <Card
      icon={<ShoppingBag className="size-4" aria-hidden="true" />}
      title={t("title")}
      desc={t("desc")}
      testid="settings-online"
    >
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="text-sm">
          <p className="font-medium" data-testid="online-state">
            {on ? t("on") : t("off")}
          </p>
          <p className="text-muted-foreground">
            {t("link")} <span className="font-mono">/t/{settings.slug}/menu</span>
          </p>
        </div>
        <Button
          type="button"
          variant={on ? "outline" : "default"}
          disabled={busy}
          onClick={() => void send("/settings/online-ordering", "PUT", { enabled: !on })}
          data-testid="online-toggle"
        >
          {on ? t("turnOff") : t("turnOn")}
        </Button>
      </div>
    </Card>
  );
}

function Card({
  icon,
  title,
  desc,
  children,
  testid,
}: {
  icon: ReactNode;
  title: string;
  desc: string;
  children: ReactNode;
  testid: string;
}) {
  return (
    <section
      className="rounded-xl border border-border bg-background shadow-sm"
      aria-label={title}
      data-testid={testid}
    >
      <header className="flex items-start gap-3 border-b border-border px-5 py-4">
        <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-tenant-accent/15 text-tenant-accent">
          {icon}
        </span>
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          <p className="text-sm text-muted-foreground">{desc}</p>
        </div>
      </header>
      <div className="p-5">{children}</div>
    </section>
  );
}

const COLOR_KEYS = ["primary", "secondary", "accent", "background"] as const;

function ProfileForm({ settings, busy, send }: { settings: Settings; busy: boolean; send: Send }) {
  const t = useTranslations("settings");
  const [name, setName] = useState(settings.commercial_name);
  const [taglineEs, setTaglineEs] = useState(settings.tagline["es-MX"] ?? "");
  const [taglineEn, setTaglineEn] = useState(settings.tagline["en-US"] ?? "");
  const [zone, setZone] = useState(settings.time_zone);
  const [colors, setColors] = useState<Colors>(settings.colors);
  const [error, setError] = useState<string | null>(null);
  const validHex = (v: string) => /^#[0-9A-Fa-f]{6}$/.test(v);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    if (!COLOR_KEYS.every((k) => validHex(colors[k]))) return setError(t("errors.color"));
    setError(null);
    void send("/settings", "PUT", {
      version: settings.version,
      commercial_name: name.trim(),
      tagline_es: taglineEs.trim() || null,
      tagline_en: taglineEn.trim() || null,
      time_zone: zone,
      colors,
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <Card
        icon={<Store className="size-4" aria-hidden="true" />}
        title={t("profile.title")}
        desc={t("profile.desc")}
        testid="settings-profile"
      >
        <div className="grid gap-4 sm:grid-cols-2">
          <label className={fieldClass}>
            {t("profile.name")}
            <input
              className={inputClass}
              value={name}
              maxLength={120}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label className={fieldClass}>
            {t("profile.timeZone")}
            <select className={inputClass} value={zone} onChange={(e) => setZone(e.target.value)}>
              {settings.time_zones.map((z) => (
                <option key={z} value={z}>
                  {t(`zones.${z.replace("America/", "")}`)}
                </option>
              ))}
            </select>
          </label>
          <label className={fieldClass}>
            {t("profile.taglineEs")}
            <input
              className={inputClass}
              value={taglineEs}
              maxLength={160}
              onChange={(e) => setTaglineEs(e.target.value)}
            />
          </label>
          <label className={fieldClass}>
            {t("profile.taglineEn")}
            <input
              className={inputClass}
              value={taglineEn}
              maxLength={160}
              onChange={(e) => setTaglineEn(e.target.value)}
            />
          </label>
          <p className="text-xs text-muted-foreground sm:col-span-2">
            {t("profile.address", { slug: settings.slug })}
          </p>
        </div>
      </Card>

      <Card
        icon={<Palette className="size-4" aria-hidden="true" />}
        title={t("colors.title")}
        desc={t("colors.desc")}
        testid="settings-colors"
      >
        <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="grid gap-4 sm:grid-cols-2">
            {COLOR_KEYS.map((k) => (
              <label key={k} className={fieldClass}>
                {t(`colors.${k}`)}
                <span className="flex items-center gap-2">
                  <input
                    type="color"
                    className="h-9 w-12 cursor-pointer rounded-md border border-border bg-background p-1"
                    value={validHex(colors[k]) ? colors[k] : settings.colors[k]}
                    onChange={(e) =>
                      setColors((c) => ({ ...c, [k]: e.target.value.toUpperCase() }))
                    }
                    aria-label={t(`colors.${k}`)}
                  />
                  <input
                    className={`${inputClass} font-mono uppercase`}
                    value={colors[k]}
                    maxLength={7}
                    onChange={(e) => setColors((c) => ({ ...c, [k]: e.target.value }))}
                    data-testid={`color-${k}`}
                  />
                </span>
                <span className="text-xs font-normal text-muted-foreground">
                  {t(`colors.${k}Hint`)}
                </span>
              </label>
            ))}
          </div>
          <Preview name={name} tagline={taglineEs} colors={colors} />
        </div>
      </Card>

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}
      <div>
        <Button type="submit" disabled={busy} data-testid="settings-save">
          {busy ? t("saving") : t("saveProfile")}
        </Button>
      </div>
    </form>
  );
}

/** How the customer menu header will look with these colours. */
function Preview({ name, tagline, colors }: { name: string; tagline: string; colors: Colors }) {
  const t = useTranslations("settings");
  return (
    <div
      className="flex flex-col gap-3 rounded-xl border border-border p-4"
      style={{ background: colors.background }}
      aria-label={t("colors.preview")}
    >
      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
        {t("colors.preview")}
      </p>
      <div
        className="relative overflow-hidden rounded-xl px-4 py-5 text-tenant-primary-foreground"
        style={{ background: colors.primary }}
      >
        <div
          className="absolute -right-6 -top-6 size-20 rounded-full opacity-40 blur-xl"
          style={{ background: colors.accent }}
        />
        <p className="relative text-lg font-semibold">{name || "—"}</p>
        {tagline ? <p className="relative text-sm opacity-90">{tagline}</p> : null}
      </div>
      <div className="flex items-center gap-2">
        <span
          className="rounded-full px-3 py-1 text-xs font-medium text-tenant-primary-foreground"
          style={{ background: colors.secondary }}
        >
          {t("colors.sampleButton")}
        </span>
        <span className="text-xs font-medium" style={{ color: colors.accent }}>
          {t("colors.sampleStamp")}
        </span>
      </div>
    </div>
  );
}

function BranchesCard({
  branches,
  zones,
  busy,
  send,
}: {
  branches: Branch[];
  zones: string[];
  busy: boolean;
  send: Send;
}) {
  const t = useTranslations("settings");
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);
  const zoneLabel = (z: string) => t(`zones.${z.replace("America/", "")}`);

  return (
    <Card
      icon={<Building2 className="size-4" aria-hidden="true" />}
      title={t("branches.title")}
      desc={t("branches.desc")}
      testid="settings-branches"
    >
      <ul className="divide-y divide-border">
        {branches.map((b) =>
          editing === b.id ? (
            <li key={b.id} className="py-3">
              <BranchForm
                zones={zones}
                branch={b}
                busy={busy}
                onCancel={() => setEditing(null)}
                onSubmit={async (v) => {
                  const ok = await send(`/settings/branches/${b.id}`, "PATCH", {
                    version: b.version,
                    name: v.name,
                    time_zone: v.time_zone,
                    address: v.address,
                    phone: v.phone,
                  });
                  if (ok) setEditing(null);
                }}
              />
            </li>
          ) : (
            <li
              key={b.id}
              className="flex flex-wrap items-center gap-3 py-3"
              data-testid="branch-row"
            >
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-2 font-medium">
                  {b.name}
                  {!b.is_active ? (
                    <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                      {t("branches.closed")}
                    </span>
                  ) : null}
                </p>
                <p className="text-xs text-muted-foreground">
                  <span className="font-mono">{b.code}</span> · {zoneLabel(b.time_zone)}
                </p>
                {formatAddress(b.address) || b.phone ? (
                  <p className="text-xs text-muted-foreground" data-testid="branch-address">
                    {[formatAddress(b.address), formatPhone(b.phone)].filter(Boolean).join(" · ")}
                  </p>
                ) : (
                  <p className="text-xs text-warning">{t("branches.noAddress")}</p>
                )}
              </div>
              <Button size="sm" variant="ghost" disabled={busy} onClick={() => setEditing(b.id)}>
                {t("edit")}
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() =>
                  void send(`/settings/branches/${b.id}`, "PATCH", {
                    version: b.version,
                    is_active: !b.is_active,
                  })
                }
              >
                {b.is_active ? t("branches.close") : t("branches.open")}
              </Button>
            </li>
          ),
        )}
      </ul>
      {adding ? (
        <div className="mt-3 rounded-lg bg-muted/30 p-3">
          <BranchForm
            zones={zones}
            busy={busy}
            onCancel={() => setAdding(false)}
            onSubmit={async (v) => {
              if (await send("/settings/branches", "POST", v)) setAdding(false);
            }}
          />
        </div>
      ) : (
        <Button
          className="mt-3"
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={() => setAdding(true)}
        >
          <Plus className="size-4" aria-hidden="true" />
          {t("branches.add")}
        </Button>
      )}
    </Card>
  );
}

function BranchForm({
  zones,
  branch,
  busy,
  onSubmit,
  onCancel,
}: {
  zones: string[];
  branch?: Branch;
  busy: boolean;
  onSubmit: (v: BranchValues) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("settings");
  const [name, setName] = useState(branch?.name ?? "");
  const [code, setCode] = useState(branch?.code ?? "");
  const [zone, setZone] = useState(branch?.time_zone ?? zones[0] ?? "America/Mexico_City");
  const [addr, setAddr] = useState<BranchAddress>(branch?.address ?? {});
  const [phone, setPhone] = useState(branch?.phone ?? "");
  const [error, setError] = useState<string | null>(null);
  const [linkNote, setLinkNote] = useState<"found" | "notFound" | "invalid" | "reading" | null>(
    null,
  );
  const { apiPrefix } = useSession();

  async function readLink(raw: string) {
    const url = raw.trim();
    setAddr((a) => ({ ...a, maps_url: url || undefined }));
    if (!url) return setLinkNote(null);
    setLinkNote("reading");
    try {
      const res = await authFetch(apiPrefix, "/settings/branches/maps-link", {
        method: "POST",
        body: JSON.stringify({ url }),
      });
      if (!res.ok) return setLinkNote("invalid");
      const d = (await res.json()) as { lat: number | null; lng: number | null };
      if (d.lat !== null && d.lng !== null) {
        setAddr((a) => ({ ...a, maps_url: url, lat: d.lat!, lng: d.lng! }));
        setLinkNote("found");
      } else setLinkNote("notFound");
    } catch {
      setLinkNote("notFound");
    }
  }
  const pin: Pin | null =
    addr.lat !== undefined && addr.lng !== undefined ? { lat: addr.lat, lng: addr.lng } : null;
  const field = (key: keyof BranchAddress) => ({
    value: String(addr[key] ?? ""),
    onChange: (e: ChangeEvent<HTMLInputElement>) => setAddr({ ...addr, [key]: e.target.value }),
  });

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return setError(t("errors.name"));
    const c = code.trim().toLowerCase();
    if (!branch && !/^[a-z0-9](?:[a-z0-9-]{0,30}[a-z0-9])?$/.test(c))
      return setError(t("errors.code"));
    if (addr.postal_code && !/^\d{5}$/.test(addr.postal_code.trim()))
      return setError(t("errors.postalCode"));
    const digits = phone.replace(/\D/g, "").replace(/^52(?=\d{10}$)/, "");
    if (digits && digits.length !== 10) return setError(t("errors.phone"));
    if (linkNote === "invalid") return setError(t("branches.mapsLinkNote.invalid"));
    setError(null);
    const clean: BranchAddress = {};
    for (const [k, v] of Object.entries(addr)) {
      const value = typeof v === "string" ? v.trim() : v;
      if (value !== "" && value !== undefined) Object.assign(clean, { [k]: value });
    }
    void onSubmit({
      code: c,
      name: name.trim(),
      time_zone: zone,
      address: clean,
      phone: digits || null,
    });
  }

  return (
    <form onSubmit={submit} className="grid gap-3 sm:grid-cols-3" data-testid="branch-form">
      <label className={fieldClass}>
        {t("branches.name")}
        <input
          className={inputClass}
          value={name}
          maxLength={120}
          placeholder={t("branches.namePlaceholder")}
          onChange={(e) => {
            setName(e.target.value);
            if (!branch)
              setCode(
                e.target.value
                  .normalize("NFD")
                  .replace(/[\u0300-\u036f]/g, "")
                  .toLowerCase()
                  .replace(/[^a-z0-9]+/g, "-")
                  .replace(/^-+|-+$/g, "")
                  .slice(0, 32),
              );
          }}
          autoFocus
        />
      </label>
      <label className={fieldClass}>
        {t("branches.code")}
        <input
          className={`${inputClass} font-mono`}
          value={code}
          disabled={Boolean(branch)}
          maxLength={32}
          onChange={(e) => setCode(e.target.value)}
        />
      </label>
      <label className={fieldClass}>
        {t("branches.phone")}
        <input
          className={inputClass}
          value={phone}
          inputMode="tel"
          maxLength={20}
          placeholder="664 123 4567"
          onChange={(e) => setPhone(e.target.value)}
          data-testid="branch-phone"
        />
      </label>
      <label className={`${fieldClass} sm:col-span-2`}>
        {t("branches.street")}
        <input
          className={inputClass}
          maxLength={160}
          placeholder={t("branches.streetPlaceholder")}
          {...field("street")}
          data-testid="branch-street"
        />
      </label>
      <label className={fieldClass}>
        {t("branches.neighborhood")}
        <input
          className={inputClass}
          maxLength={120}
          {...field("neighborhood")}
          data-testid="branch-neighborhood"
        />
      </label>
      <label className={fieldClass}>
        {t("branches.postalCode")}
        <input
          className={inputClass}
          inputMode="numeric"
          maxLength={5}
          {...field("postal_code")}
          data-testid="branch-postal"
        />
      </label>
      <label className={fieldClass}>
        {t("branches.city")}
        <input
          className={inputClass}
          maxLength={120}
          {...field("city")}
          data-testid="branch-city"
        />
      </label>
      <label className={fieldClass}>
        {t("branches.state")}
        <select
          className={inputClass}
          value={addr.state ?? ""}
          onChange={(e) => {
            const state = e.target.value;
            setAddr({ ...addr, state: state || undefined });
            const suggested = STATES[state];
            if (suggested && zones.includes(suggested)) setZone(suggested);
          }}
          data-testid="branch-state"
        >
          <option value="">{t("branches.statePick")}</option>
          {Object.keys(STATES).map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
      </label>
      <label className={`${fieldClass} sm:col-span-2`}>
        {t("branches.references")}
        <input
          className={inputClass}
          maxLength={200}
          placeholder={t("branches.referencesPlaceholder")}
          {...field("references")}
          data-testid="branch-references"
        />
      </label>
      <label className={fieldClass}>
        {t("profile.timeZone")}
        <select
          className={inputClass}
          value={zone}
          onChange={(e) => setZone(e.target.value)}
          data-testid="branch-zone"
        >
          {zones.map((z) => (
            <option key={z} value={z}>
              {t(`zones.${z.replace("America/", "")}`)}
            </option>
          ))}
        </select>
      </label>
      <label className={`${fieldClass} sm:col-span-3`}>
        {t("branches.mapsLink")}
        <input
          className={inputClass}
          type="url"
          inputMode="url"
          maxLength={500}
          placeholder="https://maps.app.goo.gl/…"
          defaultValue={addr.maps_url ?? ""}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text");
            if (text) {
              e.preventDefault();
              e.currentTarget.value = text.trim();
              void readLink(text);
            }
          }}
          onBlur={(e) => {
            if (e.target.value.trim() !== (addr.maps_url ?? "")) void readLink(e.target.value);
          }}
          data-testid="branch-maps-link"
        />
        <span
          className={cn(
            "text-xs",
            linkNote === "invalid" ? "text-destructive" : "text-muted-foreground",
          )}
          data-testid="branch-maps-link-note"
        >
          {linkNote ? t(`branches.mapsLinkNote.${linkNote}`) : t("branches.mapsLinkHint")}
        </span>
      </label>
      <div className="flex flex-col gap-1 sm:col-span-3">
        <span className="text-sm">{t("branches.pin")}</span>
        <BranchMap
          pin={pin}
          focus={addr.state ? (STATE_CENTERS[addr.state] ?? null) : null}
          onPick={(p) => setAddr((a) => ({ ...a, lat: p.lat, lng: p.lng }))}
        />
        {pin ? (
          <button
            type="button"
            className="w-fit text-xs text-muted-foreground underline"
            onClick={() =>
              setAddr((a) => {
                const next = { ...a };
                delete next.lat;
                delete next.lng;
                return next;
              })
            }
            data-testid="branch-pin-clear"
          >
            {t("branches.pinClear")}
          </button>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-sm text-destructive sm:col-span-3">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 sm:col-span-3">
        <Button type="submit" size="sm" disabled={busy}>
          {branch ? t("save") : t("create")}
        </Button>
        <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
          {t("cancel")}
        </Button>
      </div>
    </form>
  );
}

function StaffCard({ list, busy, send }: { list: StaffList; busy: boolean; send: Send }) {
  const t = useTranslations("settings");
  const locale = useLocale();
  const [adding, setAdding] = useState(false);
  const [resetting, setResetting] = useState<string | null>(null);
  const roleName = (key: string | null) => {
    const r = list.roles.find((x) => x.key === key);
    return r ? (r.name[locale] ?? r.name["es-MX"] ?? r.key) : "—";
  };
  const date = (iso: string | null) =>
    iso
      ? new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(
          new Date(iso),
        )
      : t("staff.never");

  return (
    <Card
      icon={<Users className="size-4" aria-hidden="true" />}
      title={t("staff.title")}
      desc={t("staff.desc")}
      testid="settings-staff"
    >
      <ul className="divide-y divide-border">
        {list.staff.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-3 py-3" data-testid="staff-row">
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 font-medium">
                {s.display_name ?? s.username}
                {s.is_me ? (
                  <span className="text-xs font-normal text-muted-foreground">
                    {t("staff.you")}
                  </span>
                ) : null}
                {!s.is_active ? (
                  <span className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">
                    {t("staff.disabled")}
                  </span>
                ) : null}
              </p>
              <p className="text-xs text-muted-foreground">
                @{s.username} · {t("staff.lastLogin", { when: date(s.last_login_at) })}
              </p>
            </div>
            <select
              className="h-8 rounded-md border border-border bg-background px-2 text-sm"
              value={s.role ?? ""}
              disabled={busy || s.is_me}
              aria-label={t("staff.role")}
              onChange={(e) => void send(`/staff/${s.id}`, "PATCH", { role: e.target.value })}
              data-testid="staff-role"
            >
              {list.roles.map((r) => (
                <option key={r.key} value={r.key}>
                  {roleName(r.key)}
                </option>
              ))}
            </select>
            <Button
              size="sm"
              variant="ghost"
              disabled={busy}
              onClick={() => setResetting(resetting === s.id ? null : s.id)}
            >
              <KeyRound className="size-4" aria-hidden="true" />
              {t("staff.resetPassword")}
            </Button>
            {!s.is_me ? (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => void send(`/staff/${s.id}`, "PATCH", { is_active: !s.is_active })}
              >
                {s.is_active ? t("staff.disable") : t("staff.enable")}
              </Button>
            ) : null}
            {resetting === s.id ? (
              <PasswordForm
                busy={busy}
                onCancel={() => setResetting(null)}
                onSubmit={async (password) => {
                  if (await send(`/staff/${s.id}/password`, "POST", { password }))
                    setResetting(null);
                }}
              />
            ) : null}
          </li>
        ))}
      </ul>
      {adding ? (
        <NewStaffForm
          roles={list.roles.map((r) => ({ key: r.key, label: roleName(r.key) }))}
          busy={busy}
          onCancel={() => setAdding(false)}
          onSubmit={async (body) => {
            if (await send("/staff", "POST", body)) setAdding(false);
          }}
        />
      ) : (
        <Button
          className="mt-3"
          size="sm"
          variant="outline"
          disabled={busy}
          onClick={() => setAdding(true)}
        >
          <Plus className="size-4" aria-hidden="true" />
          {t("staff.add")}
        </Button>
      )}
      <p className="mt-4 text-xs text-muted-foreground">{t("staff.sessionsNote")}</p>
    </Card>
  );
}

function PasswordForm({
  busy,
  onSubmit,
  onCancel,
}: {
  busy: boolean;
  onSubmit: (password: string) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("settings");
  const [password, setPassword] = useState("");
  return (
    <form
      className="flex w-full flex-wrap items-end gap-2 rounded-lg bg-muted/30 p-3"
      onSubmit={(e) => {
        e.preventDefault();
        void onSubmit(password);
      }}
    >
      <label className={`${fieldClass} min-w-56 flex-1`}>
        {t("staff.newPassword")}
        <input
          type="password"
          autoComplete="new-password"
          className={inputClass}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoFocus
        />
        <span className="text-xs font-normal text-muted-foreground">{t("staff.passwordHint")}</span>
      </label>
      <Button type="submit" size="sm" disabled={busy || !password}>
        {t("save")}
      </Button>
      <Button type="button" size="sm" variant="ghost" onClick={onCancel}>
        {t("cancel")}
      </Button>
    </form>
  );
}

function NewStaffForm({
  roles,
  busy,
  onSubmit,
  onCancel,
}: {
  roles: { key: string; label: string }[];
  busy: boolean;
  onSubmit: (body: {
    username: string;
    display_name: string;
    role: string;
    password: string;
  }) => Promise<void>;
  onCancel: () => void;
}) {
  const t = useTranslations("settings");
  const [f, setF] = useState({
    name: "",
    username: "",
    role: roles.find((r) => r.key === "cashier")?.key ?? roles[0]?.key ?? "",
    password: "",
  });
  const [error, setError] = useState<string | null>(null);
  const set = (k: keyof typeof f, v: string) => setF((p) => ({ ...p, [k]: v }));

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!f.name.trim()) return setError(t("errors.name"));
    if (!/^[a-z0-9._-]{3,64}$/.test(f.username.trim().toLowerCase()))
      return setError(t("errors.username"));
    if (f.password.length < 10) return setError(t("errors.auth_password_too_short"));
    setError(null);
    void onSubmit({
      username: f.username.trim().toLowerCase(),
      display_name: f.name.trim(),
      role: f.role,
      password: f.password,
    });
  }

  return (
    <form
      onSubmit={submit}
      className="mt-3 grid gap-3 rounded-lg bg-muted/30 p-3 sm:grid-cols-2"
      data-testid="staff-form"
    >
      <label className={fieldClass}>
        {t("staff.name")}
        <input
          className={inputClass}
          value={f.name}
          maxLength={120}
          onChange={(e) => set("name", e.target.value)}
          autoFocus
        />
      </label>
      <label className={fieldClass}>
        {t("staff.username")}
        <input
          className={inputClass}
          value={f.username}
          maxLength={64}
          autoComplete="off"
          onChange={(e) => set("username", e.target.value)}
        />
      </label>
      <label className={fieldClass}>
        {t("staff.role")}
        <select className={inputClass} value={f.role} onChange={(e) => set("role", e.target.value)}>
          {roles.map((r) => (
            <option key={r.key} value={r.key}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      <label className={fieldClass}>
        {t("staff.password")}
        <input
          type="password"
          autoComplete="new-password"
          className={inputClass}
          value={f.password}
          onChange={(e) => set("password", e.target.value)}
        />
        <span className="text-xs font-normal text-muted-foreground">{t("staff.passwordHint")}</span>
      </label>
      {error ? (
        <p role="alert" className="text-sm text-destructive sm:col-span-2">
          {error}
        </p>
      ) : null}
      <div className="flex gap-2 sm:col-span-2">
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
