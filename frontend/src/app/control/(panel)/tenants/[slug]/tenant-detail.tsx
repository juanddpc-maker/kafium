"use client";

import { ArrowLeft, KeyRound, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { type FormEvent, useCallback, useEffect, useState } from "react";

import { useSession } from "@/components/auth/session-gate";
import { Button } from "@/components/ui/button";
import { authFetch } from "@/lib/session";

import { SecretOnce, statusClass } from "../../tenants-table";

type Detail = {
  slug: string;
  old_slugs: string[];
  legal_name: string;
  commercial_name: string;
  status: "ACTIVE" | "PENDING" | "SUSPENDED" | "ARCHIVED";
  suspended_reason: string | null;
  created_at: string;
  time_zone: string | null;
  currency: string | null;
  branches: { code: string; name: string; status: string }[];
  people: {
    username: string;
    display_name: string | null;
    role: string;
    status: string;
    last_login_at: string | null;
  }[];
  staff_count: number;
  customer_count: number;
  order_count: number;
  audit: { action: string; details: Record<string, unknown>; at: string; by: string | null }[];
};

const inputClass =
  "h-10 w-full rounded-md border border-border bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring";

export function TenantDetail({ slug }: { slug: string }) {
  const t = useTranslations("control.detail");
  const ts = useTranslations("control.status");
  const locale = useLocale();
  const { apiPrefix, me } = useSession();
  const canWrite = me.permissions.includes("control.tenants.write");
  const [detail, setDetail] = useState<Detail | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [secret, setSecret] = useState<{ username: string; password: string } | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [confirm, setConfirm] = useState("");
  const [mode, setMode] = useState<"suspend" | "archive" | null>(null);
  const [newSlug, setNewSlug] = useState<string | null>(null);
  const [slugConfirm, setSlugConfirm] = useState("");
  const router = useRouter();
  const [adding, setAdding] = useState(false);
  const [person, setPerson] = useState({ display_name: "", username: "", role: "administrator" });
  const [editing, setEditing] = useState<{ username: string; name: string } | null>(null);

  const path = `/tenants/${encodeURIComponent(slug)}`;
  useEffect(() => {
    let cancelled = false;
    authFetch(apiPrefix, path)
      .then(async (res) => {
        if (cancelled) return;
        if (res.ok) setDetail((await res.json()) as Detail);
        else setFailed(true);
      })
      .catch(() => !cancelled && setFailed(true));
    return () => {
      cancelled = true;
    };
  }, [apiPrefix, path]);

  const send = useCallback(
    async (sub: string, method: string, body?: unknown) => {
      setBusy(true);
      setError(null);
      try {
        const res = await authFetch(apiPrefix, `${path}${sub}`, {
          method,
          body: body === undefined ? undefined : JSON.stringify(body),
        });
        const data = (await res.json().catch(() => null)) as Record<string, unknown> | null;
        if (!res.ok) {
          const code = typeof data?.code === "string" ? data.code : "";
          const known = [
            "control.confirm_slug",
            "control.reason_required",
            "control.status_invalid",
            "control.slug_invalid",
            "control.slug_taken",
            "control.slug_same",
            "control.username_taken",
            "control.last_owner",
          ];
          setError(
            known.includes(code) ? t(`errors.${code.replaceAll(".", "_")}`) : t("errors.generic"),
          );
          return null;
        }
        return data;
      } catch {
        setError(t("errors.generic"));
        return null;
      } finally {
        setBusy(false);
      }
    },
    [apiPrefix, path, t],
  );

  if (failed)
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("errors.load")}
      </p>
    );
  if (!detail)
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden="true" />…
      </p>
    );

  const when = (iso: string) =>
    new Intl.DateTimeFormat(locale, { dateStyle: "medium", timeStyle: "short" }).format(
      new Date(iso),
    );
  async function setStatus(status: string, extra: Record<string, string> = {}) {
    const d = await send("/status", "POST", { status, ...extra });
    if (d) {
      setDetail(d as Detail);
      setMode(null);
      setReason("");
      setConfirm("");
    }
  }
  async function rename(e: FormEvent) {
    e.preventDefault();
    if (!name?.trim()) return;
    const d = await send("", "PATCH", { commercial_name: name.trim() });
    if (d) {
      setDetail(d as Detail);
      setName(null);
    }
  }
  async function moveSlug(e: FormEvent) {
    e.preventDefault();
    if (!newSlug?.trim()) return;
    const d = await send("/slug", "POST", {
      new_slug: newSlug.trim().toLowerCase(),
      confirm_slug: slugConfirm.trim(),
    });
    if (d) {
      setDetail(d as Detail);
      setNewSlug(null);
      setSlugConfirm("");
      router.replace(`/control/tenants/${encodeURIComponent(String(d.slug))}`);
    }
  }
  async function addPerson(e: FormEvent) {
    e.preventDefault();
    const d = await send("/people", "POST", {
      display_name: person.display_name.trim(),
      username: person.username.trim(),
      role: person.role,
    });
    if (d) {
      setSecret({ username: String(d.username), password: String(d.temporary_password) });
      setAdding(false);
      setPerson({ display_name: "", username: "", role: "administrator" });
      const fresh = await authFetch(apiPrefix, path);
      if (fresh.ok) setDetail((await fresh.json()) as Detail);
    }
  }
  async function updatePerson(username: string, body: Record<string, unknown>) {
    const d = await send(`/people/${encodeURIComponent(username)}`, "PATCH", body);
    if (d) {
      setDetail(d as Detail);
      setEditing(null);
    }
  }
  async function resetPassword(username: string) {
    const d = await send(`/people/${encodeURIComponent(username)}/reset-password`, "POST");
    if (d) setSecret({ username, password: String(d.temporary_password) });
  }

  return (
    <div className="flex flex-col gap-6" data-testid="tenant-detail">
      <Link
        href="/control"
        className="flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="size-4" aria-hidden="true" />
        {t("back")}
      </Link>
      <header className="flex flex-wrap items-start gap-3">
        <div className="mr-auto">
          {name === null ? (
            <h1 className="text-2xl font-semibold" data-testid="tenant-title">
              {detail.commercial_name}
            </h1>
          ) : (
            <form onSubmit={rename} className="flex gap-2">
              <input
                className={inputClass}
                value={name}
                maxLength={120}
                onChange={(e) => setName(e.target.value)}
                aria-label={t("name")}
                data-testid="tenant-rename-input"
              />
              <Button disabled={busy}>{t("save")}</Button>
              <Button type="button" variant="outline" onClick={() => setName(null)}>
                {t("cancel")}
              </Button>
            </form>
          )}
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span className="font-mono">/t/{detail.slug}</span>
            <span className={statusClass(detail.status)} data-testid="tenant-status">
              {ts(detail.status)}
            </span>
            {detail.suspended_reason ? <span>· {detail.suspended_reason}</span> : null}
          </p>
        </div>
        {canWrite && name === null ? (
          <Button variant="outline" onClick={() => setName(detail.commercial_name)}>
            {t("rename")}
          </Button>
        ) : null}
      </header>

      {error ? (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-4">
        {(
          [
            ["branches", detail.branches.length],
            ["staff", detail.staff_count],
            ["customers", detail.customer_count],
            ["orders", detail.order_count],
          ] as const
        ).map(([k, v]) => (
          <div key={k} className="rounded-xl border border-border bg-background p-4 shadow-sm">
            <p className="text-xs text-muted-foreground">{t(`counts.${k}`)}</p>
            <p className="mt-1 text-2xl font-semibold tabular-nums">{v}</p>
          </div>
        ))}
      </div>

      <section className="rounded-xl border border-border bg-background p-5 shadow-sm">
        <h2 className="mb-3 font-semibold">{t("people")}</h2>
        <ul className="divide-y divide-border text-sm">
          {detail.people.map((p) => (
            <li
              key={p.username}
              className="flex flex-wrap items-center gap-3 py-2"
              data-testid="tenant-person"
            >
              {editing?.username === p.username ? (
                <form
                  className="flex gap-2"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (editing.name.trim())
                      void updatePerson(p.username, { display_name: editing.name.trim() });
                  }}
                >
                  <input
                    className={inputClass}
                    value={editing.name}
                    maxLength={120}
                    aria-label={t("name")}
                    onChange={(e) => setEditing({ username: p.username, name: e.target.value })}
                    data-testid="person-name-input"
                  />
                  <Button size="sm" disabled={busy}>
                    {t("save")}
                  </Button>
                  <Button
                    size="sm"
                    type="button"
                    variant="outline"
                    onClick={() => setEditing(null)}
                  >
                    {t("cancel")}
                  </Button>
                </form>
              ) : (
                <span className="font-medium">{p.display_name ?? p.username}</span>
              )}
              <span className="font-mono text-xs text-muted-foreground">{p.username}</span>
              {canWrite ? (
                <select
                  className="h-8 rounded-md border border-border bg-background px-2 text-xs"
                  value={p.role}
                  disabled={busy}
                  aria-label={t("role")}
                  onChange={(e) => void updatePerson(p.username, { role: e.target.value })}
                  data-testid="person-role"
                >
                  <option value="owner">{t("roles.owner")}</option>
                  <option value="administrator">{t("roles.administrator")}</option>
                </select>
              ) : (
                <span className="rounded bg-muted px-1.5 py-0.5 text-xs">
                  {t(`roles.${p.role}`)}
                </span>
              )}
              {p.status !== "ACTIVE" ? (
                <span
                  className="rounded bg-destructive/10 px-1.5 py-0.5 text-xs text-destructive"
                  data-testid="person-disabled"
                >
                  {t("personDisabled")}
                </span>
              ) : null}
              <span className="text-xs text-muted-foreground">
                {p.last_login_at
                  ? t("lastLogin", { when: when(p.last_login_at) })
                  : t("neverLoggedIn")}
              </span>
              {canWrite ? (
                <div className="ml-auto flex flex-wrap gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      setEditing({ username: p.username, name: p.display_name ?? p.username })
                    }
                    data-testid="person-edit"
                  >
                    {t("editName")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      void updatePerson(p.username, { is_active: p.status !== "ACTIVE" })
                    }
                    data-testid="person-toggle"
                  >
                    {p.status === "ACTIVE" ? t("deactivate") : t("activate")}
                  </Button>
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() => void resetPassword(p.username)}
                    data-testid="tenant-reset-password"
                  >
                    <KeyRound className="size-3.5" aria-hidden="true" />
                    {t("resetPassword")}
                  </Button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
        {canWrite && !adding ? (
          <Button
            size="sm"
            variant="outline"
            className="mt-3"
            onClick={() => setAdding(true)}
            data-testid="person-add"
          >
            {t("addPerson")}
          </Button>
        ) : null}
        {adding ? (
          <form
            onSubmit={addPerson}
            className="mt-3 grid max-w-2xl gap-3 sm:grid-cols-3"
            data-testid="person-form"
          >
            <label className="flex flex-col gap-1 text-sm">
              {t("name")}
              <input
                className={inputClass}
                value={person.display_name}
                maxLength={120}
                required
                onChange={(e) => setPerson({ ...person, display_name: e.target.value })}
                data-testid="person-new-name"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              {t("username")}
              <input
                className={`${inputClass} font-mono`}
                value={person.username}
                maxLength={64}
                minLength={3}
                required
                onChange={(e) =>
                  setPerson({
                    ...person,
                    username: e.target.value.toLowerCase().replace(/[^a-z0-9._-]/g, ""),
                  })
                }
                data-testid="person-new-username"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              {t("role")}
              <select
                className={inputClass}
                value={person.role}
                onChange={(e) => setPerson({ ...person, role: e.target.value })}
                data-testid="person-new-role"
              >
                <option value="administrator">{t("roles.administrator")}</option>
                <option value="owner">{t("roles.owner")}</option>
              </select>
            </label>
            <div className="flex gap-2 sm:col-span-3">
              <Button disabled={busy} data-testid="person-create">
                {t("addPersonSave")}
              </Button>
              <Button type="button" variant="outline" onClick={() => setAdding(false)}>
                {t("cancel")}
              </Button>
            </div>
          </form>
        ) : null}
        {secret ? (
          <div className="mt-3 flex flex-col gap-1 rounded-lg bg-success/10 p-3" role="status">
            <SecretOnce
              label={t("newPasswordFor", { username: secret.username })}
              value={secret.password}
            />
            <p className="text-xs text-muted-foreground">{t("passwordOnce")}</p>
          </div>
        ) : null}
      </section>

      <section
        className="rounded-xl border border-border bg-background p-5 shadow-sm"
        data-testid="tenant-address"
      >
        <h2 className="mb-3 font-semibold">{t("addressTitle")}</h2>
        <p className="font-mono text-sm" data-testid="tenant-address-current">
          /t/{detail.slug}
        </p>
        {detail.old_slugs.length > 0 ? (
          <p className="mt-1 text-sm text-muted-foreground" data-testid="tenant-address-old">
            {t("oldAddresses", { list: detail.old_slugs.map((o) => `/t/${o}`).join(", ") })}
          </p>
        ) : null}
        {canWrite && newSlug === null ? (
          <Button
            variant="outline"
            size="sm"
            className="mt-3"
            onClick={() => setNewSlug("")}
            data-testid="tenant-address-change"
          >
            {t("changeAddress")}
          </Button>
        ) : null}
        {newSlug !== null ? (
          <form onSubmit={moveSlug} className="mt-3 flex max-w-md flex-col gap-3">
            <label className="flex flex-col gap-1 text-sm">
              {t("newAddress")}
              <input
                className={`${inputClass} font-mono`}
                value={newSlug}
                maxLength={40}
                onChange={(e) =>
                  setNewSlug(e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""))
                }
                data-testid="tenant-address-new"
              />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              {t("addressConfirmLabel", { slug: detail.slug })}
              <input
                className={`${inputClass} font-mono`}
                value={slugConfirm}
                maxLength={40}
                onChange={(e) => setSlugConfirm(e.target.value)}
                data-testid="tenant-address-confirm"
              />
            </label>
            <p className="text-sm text-muted-foreground">{t("addressHint")}</p>
            <div className="flex gap-2">
              <Button
                disabled={busy || slugConfirm.trim() !== detail.slug || newSlug.length < 3}
                data-testid="tenant-address-save"
              >
                {t("addressSave")}
              </Button>
              <Button type="button" variant="outline" onClick={() => setNewSlug(null)}>
                {t("cancel")}
              </Button>
            </div>
          </form>
        ) : null}
      </section>

      <section className="rounded-xl border border-border bg-background p-5 shadow-sm">
        <h2 className="mb-3 font-semibold">{t("branchesTitle")}</h2>
        <ul className="flex flex-wrap gap-2 text-sm">
          {detail.branches.map((b) => (
            <li key={b.code} className="rounded-lg border border-border px-3 py-1.5">
              {b.name} <span className="font-mono text-xs text-muted-foreground">{b.code}</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-muted-foreground">{t("branchesHint")}</p>
      </section>

      {canWrite ? (
        <section
          className="flex flex-col gap-3 rounded-xl border border-border bg-background p-5 shadow-sm"
          data-testid="tenant-status-actions"
        >
          <h2 className="font-semibold">{t("statusTitle")}</h2>
          <div className="flex flex-wrap gap-2">
            {detail.status === "ACTIVE" ? (
              <Button
                variant="outline"
                onClick={() => setMode("suspend")}
                data-testid="tenant-suspend"
              >
                {t("suspend")}
              </Button>
            ) : null}
            {detail.status === "SUSPENDED" || detail.status === "PENDING" ? (
              <Button
                disabled={busy}
                onClick={() => void setStatus("ACTIVE")}
                data-testid="tenant-reactivate"
              >
                {t("reactivate")}
              </Button>
            ) : null}
            {detail.status === "ARCHIVED" ? (
              <Button
                disabled={busy}
                onClick={() => void setStatus("ACTIVE")}
                data-testid="tenant-restore"
              >
                {t("restore")}
              </Button>
            ) : (
              <Button
                variant="ghost"
                className="text-destructive"
                onClick={() => setMode("archive")}
                data-testid="tenant-archive"
              >
                {t("archive")}
              </Button>
            )}
          </div>
          {mode === "suspend" ? (
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void setStatus("SUSPENDED", { reason });
              }}
            >
              <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm">
                {t("reason")}
                <input
                  className={inputClass}
                  value={reason}
                  maxLength={200}
                  onChange={(e) => setReason(e.target.value)}
                  data-testid="tenant-reason"
                />
              </label>
              <Button disabled={busy || !reason.trim()} data-testid="tenant-suspend-confirm">
                {t("suspendConfirm")}
              </Button>
            </form>
          ) : null}
          {mode === "archive" ? (
            <form
              className="flex flex-wrap items-end gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                void setStatus("ARCHIVED", { confirm_slug: confirm });
              }}
            >
              <label className="flex min-w-64 flex-1 flex-col gap-1 text-sm">
                {t("archiveConfirmLabel", { slug: detail.slug })}
                <input
                  className={inputClass}
                  value={confirm}
                  onChange={(e) => setConfirm(e.target.value)}
                  data-testid="tenant-confirm"
                />
              </label>
              <Button
                variant="outline"
                className="text-destructive"
                disabled={busy || confirm.trim().toLowerCase() !== detail.slug}
                data-testid="tenant-archive-confirm"
              >
                {t("archiveConfirm")}
              </Button>
            </form>
          ) : null}
          <p className="text-xs text-muted-foreground">{t("statusHint")}</p>
        </section>
      ) : null}

      <section className="rounded-xl border border-border bg-background p-5 shadow-sm">
        <h2 className="mb-3 font-semibold">{t("audit")}</h2>
        {detail.audit.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("noAudit")}</p>
        ) : null}
        <ul className="divide-y divide-border text-sm" data-testid="tenant-audit">
          {detail.audit.map((a, i) => (
            <li key={i} className="flex flex-wrap gap-3 py-2">
              <span className="font-medium">{t(`actions.${a.action.replaceAll(".", "_")}`)}</span>
              {typeof a.details.reason === "string" && a.details.reason ? (
                <span className="text-muted-foreground">{a.details.reason}</span>
              ) : null}
              <span className="ml-auto text-xs text-muted-foreground">
                {a.by ?? "—"} · {when(a.at)}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
