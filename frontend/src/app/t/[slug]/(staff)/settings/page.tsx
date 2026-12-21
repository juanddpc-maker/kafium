import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { SettingsManager } from "./settings-manager";

export default async function SettingsPage() {
  const t = await getTranslations("settings");
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <SettingsManager />
    </>
  );
}
