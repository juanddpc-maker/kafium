"use client";

import { Loader2 } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { login, safeNext } from "@/lib/session";

export type LoginLabels = {
  username: string;
  password: string;
  submit: string;
  errors: { invalid: string; network: string; generic: string };
};

export function LoginForm({
  apiPrefix,
  area,
  fallback,
  homes = [],
  labels,
}: {
  apiPrefix: string;
  area: string;
  fallback: string;
  /** First screen after login by permission, in order; e.g. a cashier opens the POS. */
  homes?: { permission: string; href: string }[];
  labels: LoginLabels;
}) {
  const router = useRouter();
  const params = useSearchParams();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError(null);
    const result = await login(
      apiPrefix,
      String(form.get("username") ?? ""),
      String(form.get("password") ?? ""),
    );
    if (result.ok) {
      const home =
        homes.find((h) => result.me.permissions.includes(h.permission))?.href ?? fallback;
      router.replace(safeNext(params.get("next"), area, home));
      return;
    }
    setBusy(false);
    setError(
      result.code === "auth.invalid_credentials"
        ? labels.errors.invalid
        : result.code === "network.unreachable"
          ? labels.errors.network
          : labels.errors.generic,
    );
  }

  const input =
    "h-11 w-full rounded-lg border border-input bg-background px-3 text-base outline-none transition focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 sm:text-sm";

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
      <div className="flex flex-col gap-1.5">
        <label htmlFor="username" className="text-sm font-medium">
          {labels.username}
        </label>
        <input
          id="username"
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          className={input}
        />
      </div>
      <div className="flex flex-col gap-1.5">
        <label htmlFor="password" className="text-sm font-medium">
          {labels.password}
        </label>
        <input
          id="password"
          name="password"
          type="password"
          autoComplete="current-password"
          required
          className={input}
        />
      </div>
      {error ? (
        <p
          role="alert"
          className="rounded-lg bg-destructive/10 px-3 py-2 text-sm text-destructive"
          data-testid="login-error"
        >
          {error}
        </p>
      ) : null}
      <Button
        type="submit"
        disabled={busy}
        className="h-11 w-full bg-tenant-primary text-tenant-primary-foreground hover:bg-tenant-primary/90 dark:bg-tenant-accent dark:text-tenant-accent-foreground dark:hover:bg-tenant-accent/90"
      >
        {busy ? <Loader2 className="size-4 animate-spin" aria-hidden="true" /> : null}
        {labels.submit}
      </Button>
    </form>
  );
}
