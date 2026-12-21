"use client";

import { LogOut } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { logout } from "@/lib/session";

import { useSession } from "./session-gate";

export function UserMenu({ logoutLabel }: { logoutLabel: string }) {
  const { me, apiPrefix, loginHref } = useSession();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const name = me.user.display_name ?? me.user.username;

  return (
    <div className="flex items-center gap-3">
      <div
        className="flex size-9 shrink-0 items-center justify-center rounded-full bg-muted text-sm font-semibold"
        aria-hidden="true"
      >
        {name.charAt(0).toUpperCase()}
      </div>
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium" data-testid="current-user">
          {name}
        </p>
        <p className="truncate text-xs text-muted-foreground">@{me.user.username}</p>
      </div>
      <button
        type="button"
        aria-label={logoutLabel}
        title={logoutLabel}
        disabled={busy}
        data-testid="logout"
        onClick={async () => {
          setBusy(true);
          await logout(apiPrefix);
          router.replace(loginHref);
        }}
        className="flex size-11 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
      >
        <LogOut className="size-4" aria-hidden="true" />
      </button>
    </div>
  );
}
