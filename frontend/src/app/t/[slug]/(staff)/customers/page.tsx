import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { loadTenant } from "../../tenant-profile";
import { CustomersManager } from "./customers-manager";

export default async function CustomersPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const t = await getTranslations("customers");
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <CustomersManager slug={lookup.profile.slug} />
    </>
  );
}
