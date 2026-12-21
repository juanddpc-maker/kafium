import { getTranslations } from "next-intl/server";
import type { ReactNode } from "react";

import { SessionGate } from "@/components/auth/session-gate";
import { UserMenu } from "@/components/auth/user-menu";
import { KafiumLogo } from "@/components/kafium-logo";
import type { NavGroup } from "@/components/shell/nav";
import { SidebarFrame } from "@/components/shell/sidebar";
import { Topbar } from "@/components/shell/topbar";
import { CONTROL_API } from "@/lib/session";

// Kafium Control is always Kafium-branded, never tenant-branded.
export default async function ControlLayout({ children }: { children: ReactNode }) {
  const nav = await getTranslations("control.nav");
  const shell = await getTranslations("shell");
  const auth = await getTranslations("auth");
  const groups: NavGroup[] = [
    {
      label: shell("platform"),
      items: [
        { label: nav("tenants"), icon: "tenants", href: "/control" },
        { label: nav("plans"), icon: "plans" },
        { label: nav("support"), icon: "support" },
        { label: nav("audit"), icon: "audit" },
      ],
    },
  ];
  return (
    <SessionGate apiPrefix={CONTROL_API} loginHref="/control/login" loadingLabel={auth("checking")}>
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
        footer={<UserMenu logoutLabel={auth("logout")} />}
        topbar={<Topbar crumbs={["Kafium Control"]} />}
      >
        {children}
      </SidebarFrame>
    </SessionGate>
  );
}
