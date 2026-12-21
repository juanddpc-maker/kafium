import { getLocale, getTranslations } from "next-intl/server";

import { Card, CardDescription, CardTitle } from "@/components/ui/card";

import { SectionPlaceholder } from "../section-placeholder";
import { loadTenant } from "../tenant-profile";

export default async function MenuPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null; // the layout renders the error state
  const { profile } = lookup;
  const t = await getTranslations("tenant");
  const locale = await getLocale();
  const tagline = profile.branding.tagline[locale] ?? profile.branding.tagline["es-MX"];

  return (
    <>
      {tagline ? <p className="mb-6 text-lg text-tenant-accent">{tagline}</p> : null}
      <SectionPlaceholder section="menu" phase={3} />
      <section className="mt-8" aria-labelledby="branches-title">
        <h2 id="branches-title" className="text-xl font-semibold">
          {t("branchesTitle")}
        </h2>
        <ul className="mt-4 grid gap-4 md:grid-cols-2" data-testid="branches">
          {profile.branches.map((b) => (
            <li key={b.code}>
              <Card>
                <CardTitle>{b.name}</CardTitle>
                <CardDescription>{t("timeZone", { tz: b.time_zone })}</CardDescription>
              </Card>
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}
