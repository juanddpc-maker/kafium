import { getTranslations } from "next-intl/server";

import { StatCard } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

import { TenantsTable } from "./tenants-table";

export default async function ControlHome() {
  const t = await getTranslations("control");
  const pending = await getTranslations("pending");
  const stats = ["subscriptions", "support"] as const;
  return (
    <>
      <PageHeader title={t("title")} description={t("body")} />
      <h2 className="mb-3 text-base font-semibold">{t("nav.tenants")}</h2>
      <div className="mb-8">
        <TenantsTable />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        {stats.map((s) => (
          <StatCard
            key={s}
            label={t(`stats.${s}`)}
            hint={`${pending("status")} · ${pending("later")}`}
          />
        ))}
      </div>
    </>
  );
}
