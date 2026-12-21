import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { loadTenant } from "../../tenant-profile";
import { KitchenBoard } from "./kitchen-board";

export default async function KitchenPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const t = await getTranslations("kitchen");
  const { profile } = lookup;
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <KitchenBoard
        slug={profile.slug}
        branches={profile.branches.map((b) => ({ code: b.code, name: b.name }))}
      />
    </>
  );
}
