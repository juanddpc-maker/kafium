"use client";

import { Copy, Plus, X } from "lucide-react";
import Link from "next/link";
import { useTranslations } from "next-intl";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { authFetch } from "@/lib/session";
import { cn } from "@/lib/utils";

type Tenant = { slug: string; commercial_name: string; status: string; created_at: string };
type Created = { slug: string; owner_username: string; temporary_password: string };

const ZONES = [
  "America/Tijuana",
  "America/Hermosillo",
  "America/Mazatlan",
  "America/Chihuahua",
  "America/Mexico_City",
  "America/Monterrey",
  "America/Merida",
  "America/Cancun",
];
const inputClass =
  "h-10 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function statusClass(status: string) {
  return cn(
    "rounded-full px-2.5 py-1 text-xs font-medium",
    status === "ACTIVE" && "bg-success/10 text-success",
    status === "SUSPENDED" && "bg-warning/15 text-warning",
    status === "ARCHIVED" && "bg-muted text-muted-foreground",
    status === "PENDING" && "bg-muted text-foreground",
  );
}

/** Kafium Control: every cafeteria, and "Nueva cafetería". */
export function TenantsTable() {
  const t = useTranslations("control");
  const { apiPrefix } = useSession();
  const [rows, setRows] = useState<Tenant[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState<Created | null>(null);
  const [showArchived, setShowArchived] = useState(false);

  const load = useCallback(async () => {
    try {
      const res = await authFetch(apiPrefix, "/tenants");
      return res.ok ? ((await res.json()) as Tenant[]) : null;
    } catch {
      return null;
    }
  }, [apiPrefix]);

  useEffect(() => {
    let cancelled = false;
    load().then((r) => {
      if (cancelled) return;
      if (r) setRows(r);
      else setFailed(true);
    });
    return () => {
      cancelled = true;
    };
  }, [load]);

  if (failed)
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("table.error")}
      </p>
    );
  const visible = (rows ?? []).filter((r) => showArchived || r.status !== "ARCHIVED");
  const archived = (rows ?? []).filter((r) => r.status === "ARCHIVED").length;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={() => setCreating(true)} data-testid="tenant-new">
          <Plus className="size-4" aria-hidden="true" />
          {t("new.button")}
        </Button>
        {archived > 0 ? (
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => setShowArchived(e.target.checked)}
            />
            {t("table.showArchived", { count: archived })}
          </label>
        ) : null}
      </div>
      {created ? <CreatedNotice created={created} onClose={() => setCreated(null)} /> : null}
      <div className="overflow-x-auto rounded-xl border border-border bg-background shadow-sm">
        <table className="w-full min-w-[480px] text-left text-sm" data-testid="tenants-table">
          <thead className="border-b border-border text-xs uppercase tracking-wider text-muted-foreground">
            <tr>
              <th scope="col" className="px-5 py-3 font-semibold">
                {t("table.name")}
              </th>
              <th scope="col" className="px-5 py-3 font-semibold">
                {t("table.slug")}
              </th>
              <th scope="col" className="px-5 py-3 font-semibold">
                {t("table.status")}
              </th>
              <th scope="col" className="px-5 py-3">
                <span className="sr-only">{t("table.manage")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr
                key={r.slug}
                className="border-b border-border last:border-0"
                data-testid="tenant-row"
              >
                <td className="px-5 py-3 font-medium">{r.commercial_name}</td>
                <td className="px-5 py-3 font-mono text-xs text-muted-foreground">{r.slug}</td>
                <td className="px-5 py-3">
                  <span className={statusClass(r.status)}>{t(`status.${r.status}`)}</span>
                </td>
                <td className="px-5 py-3 text-right">
                  <Link
                    href={`/control/tenants/${r.slug}`}
                    className="text-sm font-medium underline-offset-4 hover:underline"
                    data-testid="tenant-manage"
                  >
                    {t("table.manage")}
                  </Link>
                </td>
              </tr>
            ))}
            {rows === null ? (
              <tr>
                <td colSpan={4} className="px-5 py-6 text-center text-muted-foreground">
                  …
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
      {creating ? (
        <NewTenant
          onClose={() => setCreating(false)}
          onCreated={async (c) => {
            setCreating(false);
            setCreated(c);
            const r = await load();
            if (r) setRows(r);
          }}
        />
      ) : null}
    </div>
  );
}

export function SecretOnce({ label, value }: { label: string; value: string }) {
  const t = useTranslations("control");
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="text-sm text-muted-foreground">{label}</span>
      <code className="rounded bg-muted px-2 py-1 font-mono text-sm" data-testid="secret-value">
        {value}
      </code>
      <Button
        type="button"
        size="sm"
        variant="outline"
        onClick={() => {
          void navigator.clipboard?.writeText(value).then(() => setCopied(true));
        }}
      >
        <Copy className="size-3.5" aria-hidden="true" />
        {copied ? t("copied") : t("copy")}
      </Button>
    </div>
  );
}

function CreatedNotice({ created, onClose }: { created: Created; onClose: () => void }) {
  const t = useTranslations("control.new");
  return (
    <div
      className="flex flex-col gap-2 rounded-xl border border-success/40 bg-success/10 p-4"
      role="status"
      data-testid="tenant-created"
    >
      <div className="flex items-start justify-between gap-3">
        <p className="font-medium">{t("done", { slug: created.slug })}</p>
        <Button variant="ghost" size="icon" aria-label={t("close")} onClick={onClose}>
          <X className="size-4" aria-hidden="true" />
        </Button>
      </div>
      <p className="text-sm">
        {t("ownerLogin")}{" "}
        <Link className="font-mono underline" href={`/t/${created.slug}/login`}>
          /t/{created.slug}/login
        </Link>{" "}
        · {t("user")} <span className="font-mono">{created.owner_username}</span>
      </p>
      <SecretOnce label={t("password")} value={created.temporary_password} />
      <p className="text-xs text-muted-foreground">{t("passwordOnce")}</p>
    </div>
  );
}

function NewTenant({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (c: Created) => Promise<void>;
}) {
  const t = useTranslations("control.new");
  const tz = useTranslations("settings.zones");
  const { apiPrefix } = useSession();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [slugEdited, setSlugEdited] = useState(false);
  const [zone, setZone] = useState("America/Tijuana");
  const [branch, setBranch] = useState("");
  const [owner, setOwner] = useState("");
  const [username, setUsername] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const autoSlug = (v: string) =>
    v
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 40);
  const shownSlug = slugEdited ? slug : autoSlug(name);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim() || !shownSlug || !branch.trim() || !owner.trim() || !username.trim())
      return setError(t("errors.required"));
    setBusy(true);
    setError(null);
    try {
      const res = await authFetch(apiPrefix, "/tenants", {
        method: "POST",
        body: JSON.stringify({
          commercial_name: name.trim(),
          slug: shownSlug,
          time_zone: zone,
          branch_name: branch.trim(),
          owner_display_name: owner.trim(),
          owner_username: username.trim(),
        }),
      });
      if (res.ok) return await onCreated((await res.json()) as Created);
      const code = ((await res.json().catch(() => null)) as { code?: string } | null)?.code ?? "";
      setError(
        code === "control.slug_taken"
          ? t("errors.taken")
          : code === "control.slug_invalid" || code === "request.invalid"
            ? t("errors.invalid")
            : t("errors.generic"),
      );
    } catch {
      setError(t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-foreground/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-label={t("title")}
      data-testid="tenant-form"
      onKeyDown={(e) => e.key === "Escape" && onClose()}
    >
      <form
        onSubmit={submit}
        className="flex max-h-[92dvh] w-full max-w-lg flex-col gap-4 overflow-y-auto rounded-2xl bg-background p-6 shadow-xl"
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
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("name")}
          <input
            className={inputClass}
            value={name}
            maxLength={120}
            onChange={(e) => setName(e.target.value)}
            data-testid="tenant-name"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm font-medium">
          {t("slug")}
          <div className="flex items-center gap-1">
            <span className="text-muted-foreground">/t/</span>
            <input
              className={cn(inputClass, "font-mono")}
              value={shownSlug}
              maxLength={40}
              onChange={(e) => {
                setSlugEdited(true);
                setSlug(e.target.value.toLowerCase());
              }}
              data-testid="tenant-slug"
            />
          </div>
          <span className="text-xs font-normal text-muted-foreground">{t("slugHint")}</span>
        </label>
        <div className="grid gap-4 sm:grid-cols-2">
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("branch")}
            <input
              className={inputClass}
              value={branch}
              maxLength={80}
              placeholder={t("branchPlaceholder")}
              onChange={(e) => setBranch(e.target.value)}
              data-testid="tenant-branch"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("timeZone")}
            <select className={inputClass} value={zone} onChange={(e) => setZone(e.target.value)}>
              {ZONES.map((z) => (
                <option key={z} value={z}>
                  {tz(z.replace("America/", ""))}
                </option>
              ))}
            </select>
          </label>
        </div>
        <fieldset className="flex flex-col gap-3 rounded-lg border border-border p-4">
          <legend className="px-1 text-sm font-semibold">{t("owner")}</legend>
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("ownerName")}
            <input
              className={inputClass}
              value={owner}
              maxLength={120}
              onChange={(e) => setOwner(e.target.value)}
              data-testid="tenant-owner"
            />
          </label>
          <label className="flex flex-col gap-1 text-sm font-medium">
            {t("username")}
            <input
              className={cn(inputClass, "font-mono")}
              value={username}
              maxLength={64}
              autoComplete="off"
              onChange={(e) => setUsername(e.target.value)}
              data-testid="tenant-username"
            />
          </label>
          <p className="text-xs text-muted-foreground">{t("passwordHint")}</p>
        </fieldset>
        {error ? (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        ) : null}
        <Button disabled={busy} data-testid="tenant-create">
          {t("create")}
        </Button>
      </form>
    </div>
  );
}
