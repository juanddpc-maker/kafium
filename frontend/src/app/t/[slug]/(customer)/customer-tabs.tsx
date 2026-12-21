"use client";

import { Coffee, Gift } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

import { cn } from "@/lib/utils";

const ICONS = { menu: Coffee, club: Gift } as const;

export function CustomerTabs({
  label,
  items,
}: {
  label: string;
  items: { href: string; label: string; icon: keyof typeof ICONS }[];
}) {
  const pathname = usePathname();
  return (
    <nav className="mx-auto flex w-full max-w-3xl gap-1 px-4" aria-label={label}>
      {items.map((item) => {
        const Icon = ICONS[item.icon];
        const active = pathname === item.href;
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex min-h-11 items-center gap-2 border-b-2 px-3 text-sm font-medium transition-colors",
              active
                ? "border-tenant-primary text-foreground dark:border-tenant-accent"
                : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            <Icon className="size-4" aria-hidden="true" />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}
