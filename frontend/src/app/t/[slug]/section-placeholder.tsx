import { getTranslations } from "next-intl/server";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";

export type Section = "menu" | "club" | "admin" | "pos" | "kitchen";

export async function SectionPlaceholder({ section, phase }: { section: Section; phase: number }) {
  const nav = await getTranslations("tenant.nav");
  const t = await getTranslations("tenant");
  return (
    <>
      <PageHeader title={nav(section)} description={t(`desc.${section}`)} />
      <EmptyState title={t("emptyTitle")} body={t("comingIn", { phase })} />
    </>
  );
}
