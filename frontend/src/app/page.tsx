import { tenantCssVariables } from "@kafium/branding";
import { ArrowRight, Database, LayoutDashboard, Server } from "lucide-react";
import Link from "next/link";
import { getTranslations } from "next-intl/server";
import type { CSSProperties } from "react";

import { brand } from "@kafium/branding";

import { KafiumLogo } from "@/components/kafium-logo";
import { LocaleSwitcher, ThemeToggle } from "@/components/preferences";
import { Button } from "@/components/ui/button";
import { apiGet, type PublicTenantProfile } from "@/lib/api";

export const dynamic = "force-dynamic";

const DEMO_TENANTS = [
  { slug: "casacafe", name: "Casa Café" },
  { slug: "cafeorigen", name: "Café Origen" },
];
const DEMO_SLUGS = DEMO_TENANTS.map((d) => d.slug);

function StatusRow({
  icon: Icon,
  label,
  ok,
  text,
  testId,
}: {
  icon: typeof Server;
  label: string;
  ok: boolean;
  text: string;
  testId: string;
}) {
  return (
    <li className="flex items-center gap-3 rounded-lg border border-border bg-background px-4 py-3">
      <Icon className="size-4 text-muted-foreground" aria-hidden="true" />
      <span className="text-sm">{label}</span>
      <span
        className={`ml-auto inline-flex items-center gap-2 rounded-full px-2.5 py-1 text-xs font-medium ${
          ok ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive"
        }`}
        data-testid={testId}
      >
        <span
          aria-hidden="true"
          className={`size-1.5 rounded-full ${ok ? "bg-success" : "bg-destructive"}`}
        />
        {text}
      </span>
    </li>
  );
}

export default async function HomePage() {
  const t = await getTranslations("home");
  const tenantT = await getTranslations("tenant");
  const [health, ready, ...profiles] = await Promise.all([
    apiGet("/health"),
    apiGet("/ready"),
    ...DEMO_SLUGS.map((slug) => apiGet<PublicTenantProfile>(`/api/v1/t/${slug}/public/profile`)),
  ]);

  return (
    <div className="min-h-dvh bg-muted/40">
      <header className="sticky top-0 z-20 border-b border-border bg-background/80 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6">
          <Link href="/" className="flex items-center gap-2.5 font-semibold">
            <KafiumLogo className="size-8" />
            <span>{brand.name}</span>
          </Link>
          <div className="flex items-center gap-1.5">
            <LocaleSwitcher />
            <ThemeToggle />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-10 sm:px-6">
        <section className="relative overflow-hidden rounded-3xl bg-espresso px-6 py-14 text-cream shadow-sm sm:px-12">
          <div className="absolute -right-24 -top-24 size-80 rounded-full bg-caramel/30 blur-3xl" />
          <div className="absolute -bottom-32 left-1/3 size-72 rounded-full bg-caramel/20 blur-3xl" />
          <p className="relative text-sm font-medium uppercase tracking-[0.2em] text-caramel">
            {brand.tagline}
          </p>
          <h1 className="relative mt-3 text-4xl font-semibold tracking-tight sm:text-5xl">
            {brand.name}
          </h1>
          <p className="relative mt-3 max-w-xl text-lg opacity-90">{t("descriptor")}</p>
          <p className="relative mt-6 max-w-xl text-sm opacity-75">{t("intro")}</p>
        </section>

        <div className="mt-8 grid gap-6 lg:grid-cols-3">
          <section
            className="rounded-2xl border border-border bg-background p-6 shadow-sm"
            aria-labelledby="status-title"
            data-testid="system-status"
          >
            <h2 id="status-title" className="font-semibold">
              {t("statusTitle")}
            </h2>
            <ul className="mt-4 space-y-2">
              <StatusRow
                icon={Server}
                label={t("api")}
                ok={health.ok}
                text={health.ok ? t("ok") : t("down")}
                testId="api-status"
              />
              <StatusRow
                icon={Database}
                label={t("database")}
                ok={ready.ok}
                text={ready.ok ? t("ok") : health.ok ? t("notReady") : t("down")}
                testId="db-status"
              />
            </ul>
            <div className="mt-6 border-t border-border pt-5">
              <h3 className="font-semibold">{t("controlTitle")}</h3>
              <p className="mt-1 text-sm text-muted-foreground">{t("controlBody")}</p>
              <Button asChild variant="outline" size="sm" className="mt-3">
                <Link href="/control">
                  <LayoutDashboard className="size-4" /> {t("open")}
                </Link>
              </Button>
            </div>
          </section>

          <section className="lg:col-span-2" aria-labelledby="demo-title">
            <h2 id="demo-title" className="font-semibold">
              {t("demoTitle")}
            </h2>
            <p className="mt-1 text-sm text-muted-foreground">{t("demoBody")}</p>
            <div className="mt-4 grid gap-4 sm:grid-cols-2">
              {DEMO_SLUGS.map((slug, i) => {
                const res = profiles[i];
                const p = res?.ok ? res.data : null;
                const style = p
                  ? (tenantCssVariables({
                      primary: p.branding.color_primary,
                      accent: p.branding.color_accent,
                    }) as CSSProperties)
                  : undefined;
                return (
                  <article
                    key={slug}
                    style={style}
                    className="group overflow-hidden rounded-2xl border border-border bg-background shadow-sm transition-shadow hover:shadow-md"
                  >
                    <div className="relative h-24 bg-tenant-primary">
                      <div className="absolute inset-0 overflow-hidden">
                        <div className="absolute -right-6 -top-6 size-28 rounded-full bg-tenant-accent/40 blur-xl" />
                      </div>
                      <div className="absolute bottom-0 left-5 flex size-12 translate-y-1/2 items-center justify-center rounded-xl border-4 border-background bg-tenant-primary text-lg font-bold text-tenant-primary-foreground">
                        {(p?.commercial_name ?? DEMO_TENANTS[i]!.name).charAt(0).toUpperCase()}
                      </div>
                    </div>
                    <div className="px-5 pb-5 pt-9">
                      <h3 className="font-semibold">
                        {p?.commercial_name ?? DEMO_TENANTS[i]!.name}
                      </h3>
                      <p className="text-sm text-muted-foreground">
                        {p ? tenantT("branchCount", { count: p.branches.length }) : `/t/${slug}`}
                      </p>
                      <div className="mt-4 flex flex-wrap gap-2">
                        <Button
                          asChild
                          size="sm"
                          className="bg-tenant-primary text-tenant-primary-foreground hover:bg-tenant-primary/90"
                        >
                          <Link href={`/t/${slug}/menu`}>
                            {t("openMenu")} <ArrowRight className="size-4" />
                          </Link>
                        </Button>
                        <Button asChild size="sm" variant="outline">
                          <Link href={`/t/${slug}/admin`}>{t("openPanel")}</Link>
                        </Button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        </div>
      </main>
    </div>
  );
}
