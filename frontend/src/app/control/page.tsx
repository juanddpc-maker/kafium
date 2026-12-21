import { getTranslations } from "next-intl/server";

import { EmptyState, StatCard } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export default async function ControlHome() {
  const t = await getTranslations("control");
  const tenant = await getTranslations("tenant");
  const stats = ["tenants", "subscriptions", "support"] as const;
  return (
    <>
      <PageHeader title={t("title")} description={t("body")} />
      <div className="mb-6 grid gap-4 sm:grid-cols-3">
        {stats.map((s) => (
          <StatCard key={s} label={t(`stats.${s}`)} hint={tenant("comingIn", { phase: 2 })} />
        ))}
      </div>
      <EmptyState title={tenant("emptyTitle")} body={tenant("comingIn", { phase: 2 })} />
    </>
  );
}
