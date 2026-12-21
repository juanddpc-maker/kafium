import { getTranslations } from "next-intl/server";
import Link from "next/link";
import type { ReactNode } from "react";

import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";

import { TenantBrand } from "../tenant-brand";
import { loadTenant } from "../tenant-profile";
import { CustomerTabs } from "./customer-tabs";

/** What customers see (menu, Club): light, phone-first, no staff navigation. */
export default async function CustomerLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const { profile } = lookup;
  const nav = await getTranslations("tenant.nav");
  const shell = await getTranslations("shell");
  const auth = await getTranslations("auth");
  const base = `/t/${profile.slug}`;

  return (
    <div className="flex min-h-dvh flex-col bg-tenant-background dark:bg-background">
      <header className="sticky top-0 z-20 border-b border-border/60 bg-background/85 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-3xl items-center gap-3 px-4">
          <Link href={`${base}/menu`} className="min-w-0">
            <TenantBrand profile={profile} />
          </Link>
          <div className="ml-auto flex items-center gap-1.5">
            <LocaleSwitcher />
            <ThemeToggle />
          </div>
        </div>
        <CustomerTabs
          label={shell("sections")}
          items={[
            { href: `${base}/menu`, label: nav("menu"), icon: "menu" },
            { href: `${base}/club`, label: nav("club"), icon: "club" },
          ]}
        />
      </header>
      <main className="mx-auto w-full max-w-3xl flex-1 px-4 py-6">{children}</main>
      <footer className="mx-auto flex w-full max-w-3xl items-center justify-between gap-4 px-4 py-6 text-xs text-muted-foreground">
        <span>{shell("poweredBy")}</span>
        <Link
          href={`${base}/login`}
          className="rounded-md px-2 py-1 underline-offset-4 hover:text-foreground hover:underline"
          data-testid="staff-login-link"
        >
          {auth("staffAccess")}
        </Link>
      </footer>
    </div>
  );
}
