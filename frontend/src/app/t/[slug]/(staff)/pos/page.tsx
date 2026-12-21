import { getTranslations } from "next-intl/server";

import { PageHeader } from "@/components/page-header";

import { loadTenant } from "../../tenant-profile";
import { PosTerminal } from "./pos-terminal";

export default async function PosPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null;
  const t = await getTranslations("pos");
  const { profile } = lookup;
  return (
    <>
      <PageHeader title={t("title")} description={t("desc")} />
      <PosTerminal
        slug={profile.slug}
        branches={profile.branches.map((b) => ({ code: b.code, name: b.name }))}
      />
    </>
  );
}
