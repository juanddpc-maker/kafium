import { getTranslations } from "next-intl/server";

export default async function ControlHome() {
  const t = await getTranslations("control");
  const tenant = await getTranslations("tenant");
  return (
    <>
      <h1 className="text-3xl font-semibold tracking-tight">{t("title")}</h1>
      <p className="mt-2 text-muted-foreground">{t("body")}</p>
      <p className="mt-6 text-sm">{tenant("comingIn", { phase: 2 })}</p>
    </>
  );
}
