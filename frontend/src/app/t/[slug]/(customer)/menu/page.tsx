import { MapPin, Stamp } from "lucide-react";
import { getLocale, getTranslations } from "next-intl/server";

import { EmptyState } from "@/components/empty-state";
import { PageHeader } from "@/components/page-header";
import { apiGet, type PublicMenu } from "@/lib/api";
import { formatMoney } from "@/lib/money";

import { loadTenant } from "../../tenant-profile";
import { AddToOrder, OrderProvider } from "./order-cart";

export default async function MenuPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null; // the layout renders the error state
  const { profile } = lookup;
  const t = await getTranslations("tenant");
  const nav = await getTranslations("tenant.nav");
  const locale = await getLocale();
  const tagline = profile.branding.tagline[locale] ?? profile.branding.tagline["es-MX"];
  const m = await getTranslations("menu");
  const menu = await apiGet<PublicMenu>(
    `/api/v1/t/${encodeURIComponent(profile.slug)}/public/menu`,
  );
  const text = (v: Record<string, string>) => v[locale] ?? v["es-MX"] ?? "";
  const online = await apiGet<{ enabled: boolean; branches: { code: string; name: string }[] }>(
    `/api/v1/t/${encodeURIComponent(profile.slug)}/public/orders/status`,
  );
  const ordering = online.ok && online.data.enabled && online.data.branches.length > 0;

  return (
    <>
      <section className="relative mb-8 overflow-hidden rounded-2xl bg-tenant-primary px-6 py-10 text-tenant-primary-foreground shadow-sm sm:px-10">
        <div className="absolute -right-16 -top-16 size-56 rounded-full bg-tenant-accent/30 blur-2xl" />
        <div className="absolute -bottom-20 right-24 size-40 rounded-full bg-tenant-accent/20 blur-2xl" />
        <p className="relative text-sm font-medium uppercase tracking-widest opacity-80">
          {nav("menu")}
        </p>
        <h1 className="relative mt-2 text-3xl font-semibold tracking-tight sm:text-4xl">
          {profile.commercial_name}
        </h1>
        {tagline ? <p className="relative mt-2 text-lg opacity-90">{tagline}</p> : null}
      </section>

      {!menu.ok ? (
        <p role="alert" className="mb-10 text-sm text-destructive">
          {m("loadError")}
        </p>
      ) : menu.data.categories.length === 0 ? (
        <div className="mb-10">
          <EmptyState title={nav("menu")} body={m("empty")} />
        </div>
      ) : (
        <OrderProvider
          slug={profile.slug}
          currency={menu.data.currency}
          branches={ordering && online.ok ? online.data.branches : []}
          enabled={ordering}
        >
          {ordering ? (
            <p
              className="mb-6 rounded-xl border border-tenant-accent/40 bg-tenant-accent/10 p-4 text-sm"
              data-testid="menu-ordering"
            >
              {m("order.banner")}
            </p>
          ) : null}
          <div className="mb-10 flex flex-col gap-8" data-testid="menu">
            {menu.data.categories.map((c) => (
              <section key={c.id} aria-labelledby={`cat-${c.id}`}>
                <h2 id={`cat-${c.id}`} className="mb-3 text-lg font-semibold tracking-tight">
                  {text(c.name)}
                </h2>
                <ul className="divide-y divide-border overflow-hidden rounded-xl border border-border bg-background shadow-sm">
                  {c.products.map((p) => (
                    <li key={p.id} className="flex items-start gap-4 p-4" data-testid="menu-item">
                      <div className="min-w-0 flex-1">
                        <p className="font-medium">{text(p.name)}</p>
                        {text(p.description) ? (
                          <p className="mt-0.5 text-sm text-muted-foreground">
                            {text(p.description)}
                          </p>
                        ) : null}
                        {p.modifier_groups?.length ? (
                          <dl
                            className="mt-2 flex flex-col gap-1 text-xs"
                            data-testid="menu-options"
                          >
                            {p.modifier_groups.map((g) => (
                              <div key={g.id} className="flex flex-wrap gap-x-1">
                                <dt className="font-medium">{text(g.name)}:</dt>
                                <dd className="text-muted-foreground">
                                  {g.options
                                    .map((o) =>
                                      o.price_delta_minor > 0
                                        ? `${text(o.name)} +${formatMoney(o.price_delta_minor, menu.data.currency, locale)}`
                                        : text(o.name),
                                    )
                                    .join(" · ")}
                                </dd>
                              </div>
                            ))}
                          </dl>
                        ) : null}
                        {p.is_loyalty_eligible ? (
                          <p className="mt-1 inline-flex items-center gap-1 text-xs text-tenant-accent">
                            <Stamp className="size-3.5" aria-hidden="true" />
                            {m("loyalty")}
                          </p>
                        ) : null}
                        {ordering ? (
                          <div>
                            <AddToOrder product={p} />
                          </div>
                        ) : null}
                      </div>
                      {(p.variants?.length ?? 0) > 1 ? (
                        <dl
                          className="grid shrink-0 grid-cols-[auto_auto] gap-x-3 text-right tabular-nums"
                          data-testid="menu-sizes"
                        >
                          {p.variants!.map((v) => (
                            <div key={v.id} className="contents">
                              <dt className="text-xs leading-6 text-muted-foreground">
                                {text(v.name)}
                              </dt>
                              <dd className="font-semibold">
                                {formatMoney(v.price_minor, menu.data.currency, locale)}
                              </dd>
                            </div>
                          ))}
                        </dl>
                      ) : (
                        <p className="shrink-0 text-right font-semibold tabular-nums">
                          {p.modifier_groups?.some((g) =>
                            g.options.some((o) => o.price_delta_minor > 0),
                          ) ? (
                            <span className="mr-1 text-xs font-normal text-muted-foreground">
                              {m("from")}
                            </span>
                          ) : null}
                          <span data-testid="menu-price">
                            {formatMoney(
                              p.variants?.[0]?.price_minor ?? p.price_minor,
                              menu.data.currency,
                              locale,
                            )}
                          </span>
                          {p.variants?.length === 1 ? (
                            <span className="block text-xs font-normal text-muted-foreground">
                              {text(p.variants[0]!.name)}
                            </span>
                          ) : null}
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </OrderProvider>
      )}

      <PageHeader title={t("branchesTitle")} />
      <ul className="grid gap-4 sm:grid-cols-2" data-testid="branches">
        {profile.branches.map((b) => (
          <li
            key={b.code}
            className="flex items-start gap-4 rounded-xl border border-border bg-background p-5 shadow-sm"
          >
            <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-tenant-accent/15 text-tenant-accent">
              <MapPin className="size-5" aria-hidden="true" />
            </div>
            <div>
              <p className="font-semibold">{b.name}</p>
              <p className="text-sm text-muted-foreground">{t("timeZone", { tz: b.time_zone })}</p>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
