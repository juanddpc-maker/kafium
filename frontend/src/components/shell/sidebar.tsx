"use client";

import {
  BarChart3,
  Boxes,
  ChefHat,
  Coffee,
  CreditCard,
  Gift,
  Home,
  LayoutDashboard,
  LifeBuoy,
  Menu as MenuIcon,
  Package,
  Receipt,
  ReceiptText,
  ScrollText,
  Settings,
  Store,
  X,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";

import { cn } from "@/lib/utils";

import type { NavGroup, NavIcon } from "./nav";

const ICONS: Record<NavIcon, LucideIcon> = {
  dashboard: LayoutDashboard,
  pos: CreditCard,
  kitchen: ChefHat,
  orders: ReceiptText,
  menu: Coffee,
  club: Gift,
  products: Package,
  stock: Boxes,
  reports: BarChart3,
  settings: Settings,
  tenants: Store,
  plans: Receipt,
  support: LifeBuoy,
  audit: ScrollText,
  home: Home,
};

type SidebarProps = {
  brand: ReactNode;
  groups: NavGroup[];
  soonLabel: string;
  openLabel: string;
  closeLabel: string;
  footer?: ReactNode;
  topbar: ReactNode;
  children: ReactNode;
};

/** App frame: fixed left sidebar on desktop, slide-in drawer on mobile. */
export function SidebarFrame({
  brand,
  groups,
  soonLabel,
  openLabel,
  closeLabel,
  footer,
  topbar,
  children,
}: SidebarProps) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);

  const nav = (
    <nav className="flex flex-1 flex-col gap-6 overflow-y-auto px-3 py-4">
      {groups.map((group) => (
        <div key={group.label}>
          <p className="px-3 pb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            {group.label}
          </p>
          <ul className="space-y-0.5">
            {group.items.map((item) => {
              const Icon = ICONS[item.icon];
              const active = item.href ? pathname === item.href : false;
              const body = (
                <>
                  <Icon className="size-4 shrink-0" aria-hidden="true" />
                  <span className="truncate">{item.label}</span>
                  {item.badge || !item.href ? (
                    <span
                      className={cn(
                        "ml-auto shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium",
                        active ? "bg-background/20" : "bg-muted text-muted-foreground",
                      )}
                    >
                      {item.badge ?? soonLabel}
                    </span>
                  ) : null}
                </>
              );
              return (
                <li key={item.label}>
                  {item.href ? (
                    <Link
                      href={item.href}
                      onClick={() => setOpen(false)}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "relative flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                        active
                          ? "bg-tenant-primary text-tenant-primary-foreground shadow-sm dark:bg-tenant-accent dark:text-tenant-accent-foreground"
                          : "text-foreground/80 hover:bg-muted hover:text-foreground",
                      )}
                    >
                      {body}
                    </Link>
                  ) : (
                    <span
                      aria-disabled="true"
                      className="flex cursor-not-allowed items-center gap-3 rounded-lg px-3 py-2 text-sm text-muted-foreground/70"
                    >
                      {body}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );

  const panel = (
    <div className="flex h-full flex-col">
      <div className="flex h-16 items-center border-b border-border px-5">{brand}</div>
      {nav}
      {footer ? <div className="border-t border-border px-5 py-4">{footer}</div> : null}
    </div>
  );

  return (
    <div className="min-h-dvh bg-muted/40">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-border bg-background lg:block">
        {panel}
      </aside>

      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true">
          <button
            type="button"
            aria-label={closeLabel}
            className="absolute inset-0 bg-foreground/40 backdrop-blur-sm"
            onClick={() => setOpen(false)}
          />
          <aside className="relative h-full w-72 max-w-[85vw] bg-background shadow-xl">
            <button
              type="button"
              aria-label={closeLabel}
              onClick={() => setOpen(false)}
              className="absolute right-3 top-4 rounded-md p-1.5 text-muted-foreground hover:bg-muted"
            >
              <X className="size-5" />
            </button>
            {panel}
          </aside>
        </div>
      ) : null}

      <div className="lg:pl-64">
        <header className="sticky top-0 z-20 flex h-16 items-center gap-3 border-b border-border bg-background/80 px-4 backdrop-blur sm:px-6">
          <button
            type="button"
            aria-label={openLabel}
            onClick={() => setOpen(true)}
            className="-ml-1 rounded-md p-2 text-foreground hover:bg-muted lg:hidden"
            data-testid="open-sidebar"
          >
            <MenuIcon className="size-5" />
          </button>
          {topbar}
        </header>
        <main className="mx-auto w-full max-w-6xl px-4 py-8 sm:px-6">{children}</main>
      </div>
    </div>
  );
}
