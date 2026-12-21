import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";

import { SessionGate } from "@/components/auth/session-gate";
import { UserMenu } from "@/components/auth/user-menu";
import type { NavGroup } from "@/components/shell/nav";
import { SidebarFrame } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";
import { tenantApi } from "@/lib/session";

import { pendingBadge } from "../section-placeholder";
import { TenantBrand } from "../tenant-brand";
import { loadTenant } from "../tenant-profile";

/** Staff area (admin, POS, kitchen): needs a session, has the left sidebar. */
export default async function StaffLayout({
  children,
  params,
}: {
  children: ReactNode;
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const lookup = await loadTenant(slug);
  if (lookup.kind !== "ok") return null; // the tenant layout shows the error
  const { profile } = lookup;
  const nav = await getTranslations("tenant.nav");
  const shell = await getTranslations("shell");
  const t = await getTranslations("tenant");
  const auth = await getTranslations("auth");
  const base = `/t/${profile.slug}`;

  const pending = async (key: Parameters<typeof pendingBadge>[0]) => ({
    href: `${base}/${key}`,
    badge: await pendingBadge(key),
  });

  const groups: NavGroup[] = [
    {
      label: shell("operation"),
      items: [
        { label: nav("admin"), icon: "dashboard", href: `${base}/admin` },
        { label: nav("pos"), icon: "pos", ...(await pending("pos")) },
        { label: nav("kitchen"), icon: "kitchen", ...(await pending("kitchen")) },
      ],
    },
    {
      label: shell("management"),
      items: [
        { label: nav("products"), icon: "products", href: `${base}/products` },
        { label: nav("stock"), icon: "stock", ...(await pending("stock")) },
        { label: nav("reports"), icon: "reports", ...(await pending("reports")) },
        { label: nav("settings"), icon: "settings", ...(await pending("settings")) },
      ],
    },
    {
      label: shell("customers"),
      items: [
        { label: nav("customers"), icon: "club", ...(await pending("customers")) },
        { label: nav("customerView"), icon: "menu", href: `${base}/menu` },
      ],
    },
  ];

  return (
    <SessionGate
      apiPrefix={tenantApi(profile.slug)}
      loginHref={`${base}/login`}
      loadingLabel={auth("checking")}
    >
      <SidebarFrame
        brand={
          <TenantBrand
            profile={profile}
            subtitle={t("branchCount", { count: profile.branches.length })}
          />
        }
        groups={groups}
        soonLabel={shell("soon")}
        openLabel={shell("openMenu")}
        closeLabel={shell("closeMenu")}
        footer={<UserMenu logoutLabel={auth("logout")} />}
        topbar={<Topbar crumbs={[profile.commercial_name]} />}
      >
        {children}
      </SidebarFrame>
    </SessionGate>
  );
}
