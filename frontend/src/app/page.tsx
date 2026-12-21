import Link from "next/link";
import { getTranslations } from "next-intl/server";

import { brand } from "@kafium/branding";

import { SiteHeader } from "@/components/site-header";
import { Button } from "@/components/ui/button";
import { Card, CardDescription, CardTitle } from "@/components/ui/card";
import { apiGet } from "@/lib/api";

export const dynamic = "force-dynamic";

const DEMO_TENANTS = [
  { slug: "casacafe", name: "Casa Café" },
  { slug: "cafeorigen", name: "Café Origen" },
];

function StatusDot({ ok }: { ok: boolean }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block size-2.5 rounded-full ${ok ? "bg-success" : "bg-destructive"}`}
    />
  );
}

export default async function HomePage() {
  const t = await getTranslations("home");
  const [health, ready] = await Promise.all([apiGet("/health"), apiGet("/ready")]);

  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-5xl px-4 py-12">
        <p className="text-sm font-medium uppercase tracking-widest text-accent">{brand.tagline}</p>
        <h1 className="mt-2 text-4xl font-semibold tracking-tight">{brand.name}</h1>
        <p className="mt-2 text-lg text-muted-foreground">{t("descriptor")}</p>
        <p className="mt-6 max-w-2xl">{t("intro")}</p>

        <section className="mt-10 grid gap-4 md:grid-cols-2" aria-labelledby="status-title">
          <Card data-testid="system-status">
            <CardTitle id="status-title">{t("statusTitle")}</CardTitle>
            <ul className="mt-4 space-y-3 text-sm">
              <li className="flex items-center justify-between">
                <span>{t("api")}</span>
                <span className="flex items-center gap-2" data-testid="api-status">
                  <StatusDot ok={health.ok} />
                  {health.ok ? t("ok") : t("down")}
                </span>
              </li>
              <li className="flex items-center justify-between">
                <span>{t("database")}</span>
                <span className="flex items-center gap-2" data-testid="db-status">
                  <StatusDot ok={ready.ok} />
                  {ready.ok ? t("ok") : health.ok ? t("notReady") : t("down")}
                </span>
              </li>
            </ul>
          </Card>

          <Card>
            <CardTitle>{t("controlTitle")}</CardTitle>
            <CardDescription>{t("controlBody")}</CardDescription>
            <Button asChild variant="outline" className="mt-4">
              <Link href="/control">{t("open")}</Link>
            </Button>
          </Card>
        </section>

        <section className="mt-10" aria-labelledby="demo-title">
          <h2 id="demo-title" className="text-xl font-semibold">
            {t("demoTitle")}
          </h2>
          <p className="mt-1 text-sm text-muted-foreground">{t("demoBody")}</p>
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            {DEMO_TENANTS.map((tenant) => (
              <Card key={tenant.slug}>
                <CardTitle>{tenant.name}</CardTitle>
                <CardDescription>/t/{tenant.slug}</CardDescription>
                <Button asChild className="mt-4">
                  <Link href={`/t/${tenant.slug}/menu`}>{t("openMenu")}</Link>
                </Button>
              </Card>
            ))}
          </div>
        </section>
      </main>
    </>
  );
}
