import { getTranslations } from "next-intl/server";
import { Suspense } from "react";

import { LoginForm } from "@/components/auth/login-form";
import { KafiumLogo } from "@/components/kafium-logo";
import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";
import { CONTROL_API } from "@/lib/session";

export default async function ControlLoginPage() {
  const t = await getTranslations("auth");
  return (
    <main className="flex min-h-dvh flex-col bg-muted/40">
      <div className="flex justify-end gap-1.5 p-4">
        <LocaleSwitcher />
        <ThemeToggle />
      </div>
      <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center px-4 pb-16">
        <div className="mb-8 flex items-center justify-center gap-3">
          <KafiumLogo className="size-12" />
          <div>
            <p className="text-lg font-semibold">Kafium Control</p>
            <p className="text-xs text-muted-foreground">Beyond the Cup</p>
          </div>
        </div>
        <div className="rounded-2xl border border-border bg-background p-6 shadow-sm sm:p-8">
          <h1 className="text-xl font-semibold tracking-tight" data-testid="login-title">
            {t("controlTitle")}
          </h1>
          <p className="mb-6 mt-1 text-sm text-muted-foreground">{t("controlBody")}</p>
          <Suspense>
            <LoginForm
              apiPrefix={CONTROL_API}
              area="/control"
              fallback="/control"
              labels={{
                username: t("username"),
                password: t("password"),
                submit: t("submit"),
                errors: {
                  invalid: t("errors.invalid"),
                  network: t("errors.network"),
                  generic: t("errors.generic"),
                },
              }}
            />
          </Suspense>
        </div>
      </div>
    </main>
  );
}
