import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { loadTenant } from "../../tenant-profile";
import { OrdersView } from "./orders-view";

export default async function OrdersPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const t = await getTranslations("orders");
  const { profile } = lookup;
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <OrdersView branches={profile.branches.map((b) => ({ code: b.code, name: b.name }))} />
    </>
  );
}
