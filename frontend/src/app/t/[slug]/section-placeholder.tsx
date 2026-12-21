import { getTranslations } from "next-intl/server";

export async function SectionPlaceholder({
  section,
  phase,
}: {
  section: "menu" | "club" | "admin" | "pos" | "kitchen";
  phase: number;
}) {
  const nav = await getTranslations("tenant.nav");
  const t = await getTranslations("tenant");
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight" data-testid="section-title">
        {nav(section)}
      </h1>
      <p className="mt-2 text-muted-foreground">{t("comingIn", { phase })}</p>
    </>
  );
}
