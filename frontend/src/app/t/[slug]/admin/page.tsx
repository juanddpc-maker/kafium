import { getTranslations } from "next-intl/server";

import { EmptyState, StatCard } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export default async function AdminPage() {
  const nav = await getTranslations("tenant.nav");
  const t = await getTranslations("tenant");
  const stats = ["salesToday", "orders", "clubMembers", "avgTicket"] as const;
  return (
    <>
      <PageHeader title={nav("admin")} description={t("desc.admin")} />
      <div className="mb-6 grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {stats.map((s) => (
          <StatCard key={s} label={t(`stats.${s}`)} hint={t("comingIn", { phase: 4 })} />
        ))}
      </div>
      <EmptyState title={t("emptyTitle")} body={t("comingIn", { phase: 2 })} />
    </>
  );
}
