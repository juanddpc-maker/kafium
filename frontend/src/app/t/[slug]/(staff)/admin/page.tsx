import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { AdminOverview } from "./overview";

export default async function AdminPage() {
  const nav = await getTranslations("tenant.nav");
  const t = await getTranslations("tenant");
  const admin = await getTranslations("admin");
  const stats = ["salesToday", "orders", "clubMembers", "avgTicket"] as const;
  return (
    <>
      <PageHeader title={nav("admin")} description={t("desc.admin")} />
      <AdminOverview
        labels={{
          welcome: admin("welcome", { name: "{name}" }),
          branches: admin("branches"),
          staff: admin("staff"),
          role: admin("role"),
          forbidden: admin("forbidden"),
          error: admin("error"),
          soon: t("comingIn", { phase: 4 }),
          stats: Object.fromEntries(stats.map((s) => [s, t(`stats.${s}`)])),
          roles: {
            owner: admin("roles.owner"),
            administrator: admin("roles.administrator"),
            cashier: admin("roles.cashier"),
            barista: admin("roles.barista"),
          },
        }}
      />
    </>
  );
}
