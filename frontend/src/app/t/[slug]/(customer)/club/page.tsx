import { Gift } from "lucide-react";
import { getLocale, getTranslations } from "next-intl/server";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { apiGet } from "@/lib/api";

import { loadTenant } from "../../tenant-profile";

type PublicClub = { is_active: boolean; stamps_required: number; reward: Record<string, string> };

export default async function ClubPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const t = await getTranslations("club");
  const locale = await getLocale();
  const res = await apiGet<PublicClub>(`/api/v1/t/${encodeURIComponent(slug)}/public/club`);
  if (!res.ok || !res.data.is_active) {
    return (
      <>
        <PageHeader title={t("title")} />
        <EmptyState title={t("title")} body={t("inactive")} />
      </>
    );
  }
  const club = res.data;
  const reward = club.reward[locale] ?? club.reward["es-MX"] ?? "";
  return (
    <>
      <section className="relative mb-6 overflow-hidden rounded-2xl bg-tenant-primary px-6 py-8 text-tenant-primary-foreground shadow-sm">
        <div className="absolute -right-10 -top-10 size-40 rounded-full bg-tenant-accent/30 blur-2xl" />
        <Gift className="relative mb-3 size-8" aria-hidden="true" />
        <h1 className="relative text-2xl font-semibold" data-testid="section-title">
          {t("title")} {lookup.profile.commercial_name}
        </h1>
        <p className="relative mt-2 text-lg opacity-90" data-testid="club-how">
          {t("how", { required: club.stamps_required, reward })}
        </p>
      </section>
      <ol className="mb-6 space-y-3">
        {(["step1", "step2", "step3"] as const).map((step, i) => (
          <li
            key={step}
            className="flex items-start gap-3 rounded-xl border border-border bg-background p-4 shadow-sm"
          >
            <span className="flex size-7 shrink-0 items-center justify-center rounded-full bg-tenant-accent/15 text-sm font-semibold text-tenant-accent">
              {i + 1}
            </span>
            <p className="text-sm">{t(step)}</p>
          </li>
        ))}
      </ol>
      <p className="text-sm text-muted-foreground">{t("haveCard")}</p>
    </>
  );
}
