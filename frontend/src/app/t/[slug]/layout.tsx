import { tenantCssVariables } from "@kafium/branding";
import { getTranslations } from "next-intl/server";
import type { CSSProperties, ReactNode } from "react";

import { loadTenant } from "./tenant-profile";

/** Resolves the cafeteria and applies its brand colours to everything below. */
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

  const b = lookup.profile.branding;
  // Only validated #RRGGBB values become CSS variables (see @kafium/branding).
  const style = tenantCssVariables({
    primary: b.color_primary,
    secondary: b.color_secondary,
    accent: b.color_accent,
    background: b.color_background,
  }) as CSSProperties;

  return (
    <div style={style} data-tenant={lookup.profile.slug}>
      {children}
    </div>
  );
}
