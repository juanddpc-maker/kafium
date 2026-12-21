import { getTranslations } from "next-intl/server";
import Link from "next/link";
import { Suspense } from "react";

import { LoginForm } from "@/components/auth/login-form";
import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";
import { tenantApi } from "@/lib/session";

import { TenantBrand } from "../tenant-brand";
import { loadTenant } from "../tenant-profile";

export default async function TenantLoginPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const { profile } = lookup;
  const t = await getTranslations("auth");
  const shell = await getTranslations("shell");
  const base = `/t/${profile.slug}`;

  return (
    <main className="relative flex min-h-dvh flex-col bg-tenant-background dark:bg-background">
      <div className="flex justify-end gap-1.5 p-4">
        <LocaleSwitcher />
        <ThemeToggle />
      </div>
      <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4 pb-16">
        <div className="mb-8 flex justify-center">
          <TenantBrand profile={profile} size="lg" />
        </div>
        <div className="rounded-2xl border border-border bg-background p-6 shadow-sm sm:p-8">
          <h1 className="text-xl font-semibold tracking-tight" data-testid="login-title">
            {t("staffTitle")}
          </h1>
          <p className="mb-6 mt-1 text-sm text-muted-foreground">
            {t("staffBody", { name: profile.commercial_name })}
          </p>
          <Suspense>
            <LoginForm
              apiPrefix={tenantApi(profile.slug)}
              area={base}
              fallback={`${base}/admin`}
              homes={[
                { permission: "admin.dashboard.read", href: `${base}/admin` },
                { permission: "pos.access", href: `${base}/pos` },
                { permission: "kitchen.access", href: `${base}/kitchen` },
              ]}
              labels={{
                username: t("username"),
                password: t("password"),
                submit: t("submit"),
                errors: {
                  invalid: t("errors.invalid"),
                  network: t("errors.network"),
                  generic: t("errors.generic"),
                },
              }}
            />
          </Suspense>
        </div>
        <Link
          href={`${base}/menu`}
          className="mt-6 text-center text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline"
        >
          {t("backToMenu")}
        </Link>
      </div>
      <p className="pb-6 text-center text-xs text-muted-foreground">{shell("poweredBy")}</p>
    </main>
  );
}
