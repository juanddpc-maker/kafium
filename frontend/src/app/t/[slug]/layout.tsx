import { tenantCssVariables } from "@kafium/branding";
import Link from "next/link";
import { getTranslations } from "next-intl/server";
import type { CSSProperties, ReactNode } from "react";

import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";

import { loadTenant } from "./tenant-profile";

const SECTIONS = ["menu", "club", "admin", "pos", "kitchen"] as const;

export default async function TenantLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);

  if (lookup.kind !== "ok") {
    const t = await getTranslations(lookup.kind === "unavailable" ? "unavailable" : "apiDown");
    return (
      <main className="mx-auto flex min-h-dvh max-w-md flex-col justify-center gap-3 px-4 text-center">
        <h1 className="text-2xl font-semibold" data-testid="tenant-error">
          {t("title")}
        </h1>
        <p className="text-muted-foreground">{t("body")}</p>
      </main>
    );
  }

  const { profile } = lookup;
  const nav = await getTranslations("tenant.nav");
  const b = profile.branding;
  // Only validated #RRGGBB values become CSS variables (see @kafium/branding).
  const style = tenantCssVariables({
    primary: b.color_primary,
    secondary: b.color_secondary,
    accent: b.color_accent,
    background: b.color_background,
  }) as CSSProperties;

  return (
    <div style={style} className="min-h-dvh" data-tenant={profile.slug}>
      <header className="bg-tenant-primary text-tenant-primary-foreground">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between px-4">
          <Link href={`/t/${profile.slug}/menu`} className="font-semibold" data-testid="tenant-name">
            {profile.commercial_name}
          </Link>
          <div className="flex items-center gap-2">
            <LocaleSwitcher />
            <ThemeToggle />
          </div>
        </div>
        <nav className="mx-auto flex max-w-5xl gap-4 overflow-x-auto px-4 pb-2 text-sm">
          {SECTIONS.map((s) => (
            <Link key={s} href={`/t/${profile.slug}/${s}`} className="opacity-90 hover:opacity-100">
              {nav(s)}
            </Link>
          ))}
        </nav>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-10">{children}</main>
      <footer className="py-8 text-center text-xs text-muted-foreground">Powered by Kafium</footer>
    </div>
  );
}
