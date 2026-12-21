import { tenantCssVariables } from "@kafium/branding";
import { getTranslations } from "next-intl/server";
import type { CSSProperties, ReactNode } from "react";

import type { NavGroup } from "@/components/shell/nav";
import { SidebarFrame } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";

import { loadTenant } from "./tenant-profile";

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
  const shell = await getTranslations("shell");
  const t = await getTranslations("tenant");
  const base = `/t/${profile.slug}`;
  const b = profile.branding;
  // Only validated #RRGGBB values become CSS variables (see @kafium/branding).
  const style = tenantCssVariables({
    primary: b.color_primary,
    secondary: b.color_secondary,
    accent: b.color_accent,
    background: b.color_background,
  }) as CSSProperties;

  const groups: NavGroup[] = [
    {
      label: shell("operation"),
      items: [
        { label: nav("admin"), icon: "dashboard", href: `${base}/admin` },
        { label: nav("pos"), icon: "pos", href: `${base}/pos` },
        { label: nav("kitchen"), icon: "kitchen", href: `${base}/kitchen` },
      ],
    },
    {
      label: shell("customers"),
      items: [
        { label: nav("menu"), icon: "menu", href: `${base}/menu` },
        { label: nav("club"), icon: "club", href: `${base}/club` },
      ],
    },
    {
      label: shell("management"),
      items: [
        { label: nav("products"), icon: "products" },
        { label: nav("stock"), icon: "stock" },
        { label: nav("reports"), icon: "reports" },
        { label: nav("settings"), icon: "settings" },
      ],
    },
  ];

  const brand = (
    <div className="flex min-w-0 items-center gap-3">
      <div className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-tenant-primary text-sm font-bold text-tenant-primary-foreground shadow-sm dark:bg-tenant-accent dark:text-tenant-accent-foreground">
        {profile.commercial_name.charAt(0)}
      </div>
      <div className="min-w-0">
        <p className="truncate text-sm font-semibold" data-testid="tenant-name">
          {profile.commercial_name}
        </p>
        <p className="truncate text-xs text-muted-foreground">
          {t("branchCount", { count: profile.branches.length })}
        </p>
      </div>
    </div>
  );

  return (
    <div style={style} data-tenant={profile.slug}>
      <SidebarFrame
        brand={brand}
        groups={groups}
        soonLabel={shell("soon")}
        openLabel={shell("openMenu")}
        closeLabel={shell("closeMenu")}
        footer={<p className="text-xs text-muted-foreground">{shell("poweredBy")}</p>}
        topbar={<Topbar crumbs={[profile.commercial_name]} />}
      >
        {children}
      </SidebarFrame>
    </div>
  );
}
