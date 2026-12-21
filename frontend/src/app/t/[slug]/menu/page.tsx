import { MapPin } from "lucide-react";
import { getLocale, getTranslations } from "next-intl/server";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

import { loadTenant } from "../tenant-profile";

export default async function MenuPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null; // the layout renders the error state
  const { profile } = lookup;
  const t = await getTranslations("tenant");
  const nav = await getTranslations("tenant.nav");
  const locale = await getLocale();
  const tagline = profile.branding.tagline[locale] ?? profile.branding.tagline["es-MX"];

  return (
    <>
      <section className="relative mb-8 overflow-hidden rounded-2xl bg-tenant-primary px-6 py-10 text-tenant-primary-foreground shadow-sm sm:px-10">
        <div className="absolute -right-16 -top-16 size-56 rounded-full bg-tenant-accent/30 blur-2xl" />
        <div className="absolute -bottom-20 right-24 size-40 rounded-full bg-tenant-accent/20 blur-2xl" />
        <p className="relative text-sm font-medium uppercase tracking-widest opacity-80">
          {nav("menu")}
        </p>
        <h1 className="relative mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
          {profile.commercial_name}
        </h1>
        {tagline ? <p className="relative mt-2 text-lg opacity-90">{tagline}</p> : null}
      </section>

      <PageHeader title={t("branchesTitle")} />
      <ul className="mb-10 grid gap-4 md:grid-cols-2 xl:grid-cols-3" data-testid="branches">
        {profile.branches.map((b) => (
          <li
            key={b.code}
            className="flex items-start gap-4 rounded-xl border border-border bg-background p-5 shadow-sm"
          >
            <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-tenant-accent/15 text-tenant-accent">
              <MapPin className="size-5" aria-hidden="true" />
            </div>
            <div>
              <p className="font-semibold">{b.name}</p>
              <p className="text-sm text-muted-foreground">{t("timeZone", { tz: b.time_zone })}</p>
            </div>
          </li>
        ))}
      </ul>
      <EmptyState title={t("emptyTitle")} body={t("comingIn", { phase: 3 })} />
    </>
  );
}
