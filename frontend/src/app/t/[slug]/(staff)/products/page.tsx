import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { ProductsManager } from "./products-manager";

export default async function ProductsPage() {
  const t = await getTranslations("products");
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <ProductsManager />
    </>
  );
}
