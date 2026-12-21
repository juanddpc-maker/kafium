import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";

import { KafiumLogo } from "@/components/kafium-logo";
import type { NavGroup } from "@/components/shell/nav";
import { SidebarFrame } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";

// Kafium Control is always Kafium-branded, never tenant-branded.
export default async function ControlLayout({ children }: { children: ReactNode }) {
  const nav = await getTranslations("control.nav");
  const shell = await getTranslations("shell");
  const groups: NavGroup[] = [
    {
      label: shell("platform"),
      items: [
        { label: nav("home"), icon: "home", href: "/control" },
        { label: nav("tenants"), icon: "tenants" },
        { label: nav("plans"), icon: "plans" },
        { label: nav("support"), icon: "support" },
        { label: nav("audit"), icon: "audit" },
      ],
    },
  ];
  return (
    <SidebarFrame
      brand={
        <div className="flex items-center gap-3">
          <KafiumLogo className="size-9" />
          <div>
            <p className="text-sm font-semibold">Kafium Control</p>
            <p className="text-xs text-muted-foreground">Beyond the Cup</p>
          </div>
        </div>
      }
      groups={groups}
      soonLabel={shell("soon")}
      openLabel={shell("openMenu")}
      closeLabel={shell("closeMenu")}
      topbar={<Topbar crumbs={["Kafium Control"]} />}
    >
      {children}
    </SidebarFrame>
  );
}
