import Link from "next/link";
import { getTranslations } from "next-intl/server";

import { KafiumLogo } from "@/components/kafium-logo";
import { Button } from "@/components/ui/button";

export default async function NotFound() {
  const t = await getTranslations("notFound");
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-4 px-4 text-center">
      <KafiumLogo className="size-12" />
      <h1 className="text-2xl font-semibold" data-testid="not-found-title">
        {t("title")}
      </h1>
      <p className="text-muted-foreground">{t("body")}</p>
      <Button asChild variant="outline">
        <Link href="/">{t("back")}</Link>
      </Button>
    </main>
  );
}
